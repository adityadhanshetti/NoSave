import io
import math
from pathlib import Path
from typing import List, Dict, Any, Optional
import structlog
import pandas as pd
from app.nlp.normalizer import normalize_text
from app.nlp.entity_extractor import extract_chunk_nlp_features

logger = structlog.get_logger(__name__)


class ExcelParser:
    """High-fidelity parser for Spreadsheets (.xlsx, .xls, .xlsm, .csv, .tsv).
    Extracts multi-sheet tabular data, schemas, column summaries, and splits rows
    into semantically enriched Markdown tables with headers preserved on every chunk.
    """

    def __init__(self, rows_per_chunk: int = 25, max_chars_per_chunk: int = 1500):
        self.rows_per_chunk = rows_per_chunk
        self.max_chars_per_chunk = max_chars_per_chunk

    def parse(self, file_path: str) -> List[Dict[str, Any]]:
        path = Path(file_path)
        suffix = path.suffix.lower()

        sheets_dict: Dict[str, pd.DataFrame] = {}

        try:
            if suffix in (".csv", ".tsv"):
                sep = "\t" if suffix == ".tsv" else ","
                # Detect encoding or fallback to utf-8 / latin-1
                try:
                    df = pd.read_csv(str(path), sep=sep, encoding="utf-8")
                except UnicodeDecodeError:
                    df = pd.read_csv(str(path), sep=sep, encoding="latin-1")
                sheet_name = path.stem
                sheets_dict[sheet_name] = df
            else:
                # Excel formats (.xlsx, .xls, .xlsm)
                engine = "openpyxl" if suffix in (".xlsx", ".xlsm") else None
                sheets_dict = pd.read_excel(str(path), sheet_name=None, engine=engine)
        except Exception as e:
            logger.error("Failed to read spreadsheet file", error=str(e), file=str(path))
            raise RuntimeError(f"Spreadsheet read error: {e}")

        if not sheets_dict:
            raise ValueError(f"No sheets or tabular data found in {path.name}")

        all_chunks: List[Dict[str, Any]] = []
        global_chunk_idx = 0

        for sheet_idx, (sheet_name, raw_df) in enumerate(sheets_dict.items()):
            if raw_df is None or raw_df.empty:
                continue

            # Clean and normalize DataFrame
            df = self._clean_dataframe(raw_df)
            if df.empty or len(df.columns) == 0:
                continue

            total_rows, total_cols = df.shape
            columns = [str(c) for c in df.columns]

            # 1. Sheet Overview & Schema Summary Chunk
            summary_content = self._generate_sheet_summary(
                filename=path.name,
                sheet_name=sheet_name,
                df=df,
                total_rows=total_rows,
                total_cols=total_cols,
                columns=columns
            )
            all_chunks.append({
                "content": summary_content,
                "chunk_type": "table",
                "page_number": sheet_idx + 1,
                "metadata": {
                    "source": path.name,
                    "sheet_name": sheet_name,
                    "sheet_index": sheet_idx + 1,
                    "chunk_type": "sheet_summary",
                    "chunk_index": global_chunk_idx,
                    "total_rows": total_rows,
                    "total_columns": total_cols,
                    "columns": columns
                }
            })
            global_chunk_idx += 1

            # 2. Master Entity Directory Table Chunk (Core Identity & Roster for full-list extraction)
            # Identify core identity columns (ID, Name, Email, PRN, Roll, CGPA, Status, etc.)
            core_patterns = ["id", "name", "email", "prn", "roll", "usn", "cgpa", "percentage", "status", "branch", "dept", "role", "title"]
            core_cols = [c for c in columns if any(pat in str(c).lower() for pat in core_patterns)]
            
            # Keep up to 8 core columns or fallback to first 6 columns
            if len(core_cols) > 8:
                core_cols = core_cols[:8]
            elif len(core_cols) < 2 and total_cols > 0:
                core_cols = columns[:min(6, total_cols)]

            if core_cols and total_rows > 0:
                # Up to 80 rows per master directory chunk so it fits cleanly in context
                master_batch_size = 80
                for m_start in range(0, total_rows, master_batch_size):
                    m_end = min(m_start + master_batch_size, total_rows)
                    master_sub_df = df[core_cols].iloc[m_start:m_end]
                    
                    master_lines = [
                        f"### Spreadsheet `{sheet_name}` Master Directory: Core Entity & Student Roster List (Rows {m_start + 1} to {m_end} of {total_rows})",
                        f"- **Workbook**: `{path.name}` | **Sheet**: `{sheet_name}` | **Total Records**: {total_rows}",
                        f"- **Core Identification Fields**: {', '.join(core_cols)}",
                        "",
                        master_sub_df.to_markdown(index=False),
                        ""
                    ]
                    master_content = "\n".join(master_lines)
                    master_nlp_meta = extract_chunk_nlp_features(master_content)
                    
                    all_chunks.append({
                        "content": master_content,
                        "chunk_type": "table",
                        "page_number": sheet_idx + 1,
                        "metadata": {
                            "source": path.name,
                            "sheet_name": sheet_name,
                            "sheet_index": sheet_idx + 1,
                            "chunk_type": "master_directory",
                            "chunk_index": global_chunk_idx,
                            "row_start": m_start + 1,
                            "row_end": m_end,
                            "total_rows": total_rows,
                            "total_columns": len(core_cols),
                            "columns": core_cols,
                            "nlp_keywords": master_nlp_meta.get("keywords", []),
                            "entities": master_nlp_meta.get("entities", {})
                        }
                    })
                    global_chunk_idx += 1

            # 3. Row Window Detailed Chunks with persistent headers
            if total_cols >= 18:
                batch_size = 6
            elif total_cols >= 10:
                batch_size = 10
            elif total_cols >= 5:
                batch_size = 15
            else:
                batch_size = min(25, self.rows_per_chunk)

            for start_idx in range(0, total_rows, batch_size):
                end_idx = min(start_idx + batch_size, total_rows)
                sub_df = df.iloc[start_idx:end_idx]

                chunk_content = self._format_row_batch(
                    filename=path.name,
                    sheet_name=sheet_name,
                    sub_df=sub_df,
                    start_row=start_idx + 1,
                    end_row=end_idx,
                    total_rows=total_rows,
                    columns=columns
                )

                nlp_meta = extract_chunk_nlp_features(chunk_content)

                all_chunks.append({
                    "content": chunk_content,
                    "chunk_type": "table",
                    "page_number": sheet_idx + 1,
                    "metadata": {
                        "source": path.name,
                        "sheet_name": sheet_name,
                        "sheet_index": sheet_idx + 1,
                        "chunk_type": "row_batch",
                        "chunk_index": global_chunk_idx,
                        "row_start": start_idx + 1,
                        "row_end": end_idx,
                        "total_rows": total_rows,
                        "total_columns": total_cols,
                        "columns": columns,
                        "nlp_keywords": nlp_meta.get("keywords", []),
                        "entities": nlp_meta.get("entities", {})
                    }
                })
                global_chunk_idx += 1

        if not all_chunks:
            # Fallback if all sheets were blank
            all_chunks.append({
                "content": f"### Spreadsheet: {path.name}\n(Empty or unreadable spreadsheet file)",
                "chunk_type": "table",
                "page_number": 1,
                "metadata": {"source": path.name, "empty": True}
            })

        logger.info(
            "Spreadsheet parsed into semantic chunks",
            file=path.name,
            sheets=len(sheets_dict),
            total_chunks=len(all_chunks)
        )
        return all_chunks

    def _clean_dataframe(self, df: pd.DataFrame) -> pd.DataFrame:
        """Cleans empty rows/cols, formats datetimes, and normalizes headers."""
        # Drop rows and columns that are completely NaN
        df = df.dropna(how="all").dropna(axis=1, how="all").copy()

        # Normalize column names
        cleaned_cols = []
        for i, col in enumerate(df.columns):
            import re
            c_str = re.sub(r"\s+", " ", str(col)).strip()
            if not c_str or c_str.lower().startswith("unnamed:"):
                cleaned_cols.append(f"Column_{i + 1}")
            else:
                cleaned_cols.append(c_str)
        df.columns = cleaned_cols

        # Format datetimes and floats nicely
        for col in df.columns:
            if pd.api.types.is_datetime64_any_dtype(df[col]):
                df[col] = df[col].dt.strftime("%Y-%m-%d").fillna("")
            elif pd.api.types.is_float_dtype(df[col]):
                # If all non-null floats are actually integers, cast to integer string
                non_null = df[col].dropna()
                if not non_null.empty and (non_null % 1 == 0).all():
                    df[col] = df[col].apply(lambda x: "" if pd.isna(x) else str(int(x)))

        # Fill remaining NaNs with empty string
        df = df.fillna("")
        return df

    def _generate_sheet_summary(
        self,
        filename: str,
        sheet_name: str,
        df: pd.DataFrame,
        total_rows: int,
        total_cols: int,
        columns: List[str]
    ) -> str:
        """Generates an overview of the sheet, schema, column stats, and preview."""
        lines = [
            f"### Spreadsheet Overview: `{sheet_name}`",
            f"- **Workbook**: `{filename}`",
            f"- **Sheet Name**: `{sheet_name}`",
            f"- **Total Rows**: {total_rows}",
            f"- **Total Columns**: {total_cols}",
            f"- **Columns**: {', '.join(columns)}",
            ""
        ]

        # Numeric column statistics if available
        numeric_cols = df.select_dtypes(include=["number"]).columns.tolist()
        if numeric_cols:
            lines.append("**Numeric Column Summaries:**")
            for ncol in numeric_cols[:8]:
                series = pd.to_numeric(df[ncol], errors="coerce").dropna()
                if not series.empty:
                    s_sum = series.sum()
                    s_min = series.min()
                    s_max = series.max()
                    s_mean = series.mean()
                    lines.append(
                        f"- `{ncol}`: Total={s_sum:,.2f}, Mean={s_mean:,.2f}, Min={s_min:,.2f}, Max={s_max:,.2f}"
                    )
            lines.append("")

        # Sample rows preview (top 3)
        lines.append("**Sample Data Preview (First 3 Rows):**")
        preview_df = df.head(3)
        try:
            lines.append(preview_df.to_markdown(index=False))
        except Exception:
            lines.append(str(preview_df))

        return "\n".join(lines)

    def _format_row_batch(
        self,
        filename: str,
        sheet_name: str,
        sub_df: pd.DataFrame,
        start_row: int,
        end_row: int,
        total_rows: int,
        columns: List[str]
    ) -> str:
        """Formats a batch of rows as a Markdown table plus key-value representations."""
        header = f"### Sheet `{sheet_name}` (Rows {start_row} to {end_row} of {total_rows})\n"

        # 1. Markdown Table representation
        try:
            md_table = sub_df.to_markdown(index=False)
        except Exception:
            # Fallback simple markdown table builder
            header_row = "| " + " | ".join(columns) + " |"
            sep_row = "| " + " | ".join(["---"] * len(columns)) + " |"
            data_rows = []
            for _, row in sub_df.iterrows():
                data_rows.append("| " + " | ".join(str(row[c]) for c in columns) + " |")
            md_table = "\n".join([header_row, sep_row] + data_rows)

        # 2. Key-Value Row representation (super helpful for dense semantic search matching)
        kv_lines = []
        for idx, row in sub_df.iterrows():
            row_items = [f"{col}: {row[col]}" for col in columns if str(row[col]).strip() != ""]
            if row_items:
                kv_lines.append(f"- Row {idx + 1}: " + " | ".join(row_items))

        result = f"{header}\n{md_table}\n"
        if kv_lines and len(columns) <= 15:
            result += "\n**Detailed Row Records:**\n" + "\n".join(kv_lines)

        return result


excel_parser = ExcelParser()
