/**
 * Centralized Prompt Constants for NOSave Frontend
 */

export const STARTER_PROMPTS = [
  { 
    title: 'Vector Indexing', 
    desc: 'How does pgvector HNSW cosine distance search work?' 
  },
  { 
    title: 'Synthesize Insights', 
    desc: 'Summarize the key takeaways from my indexed files.' 
  },
  { 
    title: 'Python Extraction', 
    desc: 'Write a clean script to process tabular CSV documents.' 
  },
  { 
    title: 'Visual Analysis', 
    desc: 'Attach an image to extract text, tables, or spatial diagrams.' 
  },
];

export const INPUT_PLACEHOLDER_PROMPT = 
  'Message your local knowledge vault... (Shift + Enter for newline)';

export const PRIVACY_PROMISE_NOTICE = 
  'Stored locally on this device in PostgreSQL pgvector • 0 Network Calls';
