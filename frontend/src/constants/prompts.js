/**
 * Centralized Prompt Constants for NOSave Frontend
 */

export const STARTER_PROMPTS = [
  {
    title: 'Summarize',
    desc: 'Summarize the key takeaways from my indexed files.'
  },
  {
    title: 'Find Answers',
    desc: 'What does my document say about deadlines and requirements?'
  },
  {
    title: 'Extract Data',
    desc: 'List every row in my spreadsheet with names and emails.'
  },
  {
    title: 'Compare',
    desc: 'Compare the main points of my two most recent documents.'
  },
];

export const INPUT_PLACEHOLDER_PROMPT =
  'Ask about your documents... (Shift + Enter for newline)';

export const PRIVACY_PROMISE_NOTICE =
  'Stored locally on this device in an embedded SQLite file • 0 Network Calls';
