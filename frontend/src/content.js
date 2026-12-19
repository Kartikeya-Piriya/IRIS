// The words on each workspace's opening screen. A starter fills the message box with `prompt`.
export const WORKSPACES = [
  {
    id: 'chat', label: 'Conversation', capability: 'chat', placeholder: 'Ask anything',
    title: 'Confidential work, kept in-house.',
    intro: 'Ask a question, read files and pictures, or hand over a whole job. The AI runs on your own computers.',
    starters: [
      { name: 'Draft a letter', get: 'asking a vendor for an earlier delivery date', prompt: 'Draft a short, polite letter asking a vendor to deliver the valves two weeks earlier.' },
      { name: 'Explain a method', get: 'such as what a HAZOP study checks', prompt: 'Explain what a HAZOP study checks, in simple words.' },
      { name: 'Write a formula', get: 'that flags late deliveries in Excel', prompt: 'Write an Excel formula that marks a delivery as late when the date in B2 is after the date in C2.' },
    ],
  },
  {
    id: 'documents', label: 'Documents', capability: 'documents', placeholder: 'Ask about the selected file',
    title: 'Ask the file. See the page.',
    intro: 'Add a file and ask about it. The answer comes only from that file, with the page it was found on.',
    starters: [
      { name: 'Explain this document', get: 'from start to end', prompt: 'Explain this document' },
      { name: 'Find limits and deadlines', get: 'in an SOP, contract or tender', prompt: 'List every limit, rule and deadline in this document' },
      { name: 'Find who approves', get: 'and up to what amount', prompt: 'Who must approve a purchase, and up to what amount?' },
    ],
  },
  {
    id: 'vision', label: 'Vision', capability: 'vision', placeholder: 'Ask about the picture',
    title: 'Show it. Ask about it.',
    intro: 'Add a photo, gauge or drawing. IRIS looks at it and reads any text in it.',
    starters: [
      { name: 'Read an instrument', get: 'its tag and its reading', prompt: 'What is the instrument tag and what does it read?' },
      { name: 'List the labels', get: 'on a drawing or nameplate', prompt: 'List every label and number in this picture' },
      { name: 'Describe the condition', get: 'in an inspection photo', prompt: 'Describe the condition of the equipment in this picture' },
    ],
  },
  {
    id: 'agents', label: 'Agents', capability: 'agents', placeholder: 'Describe the job and the files you want back',
    title: 'Hand over the job. Get the files.',
    intro: 'Add what the job needs. IRIS reads it, does the work step by step, and checks every file it makes.',
    starters: [
      { name: 'Compare bids', get: 'and get an approval note, slides and a sheet', prompt: 'Compare the vendor bids against the rules and prepare an approval note in Word, a short PowerPoint and an Excel sheet.', format: '' },
      { name: 'Make a presentation', get: 'from the files you add', prompt: 'Summarise these files as a short presentation.', format: 'pptx' },
      { name: 'Write a script', get: 'that has been run and tested', prompt: 'Write a Python script that ', format: 'code' },
    ],
  },
];

export const FORMATS = [['', 'Auto'], ['docx', 'Word'], ['pptx', 'PowerPoint'], ['xlsx', 'Excel'], ['code', 'Script'], ['text', 'Text only']];
