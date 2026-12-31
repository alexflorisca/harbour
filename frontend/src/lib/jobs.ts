const LABELS: Record<string, string> = {
  process: 'Reading text',
  layout: 'Formatting documents',
  title: 'Writing titles',
  organise: 'Organising',
  embed: 'Indexing for meaning search',
  embed_backfill: 'Preparing meaning search',
  title_backfill: 'Finding untitled items',
  vocab_backfill: 'Building spelling suggestions',
  import_file: 'Importing',
  mail_poll: 'Checking email',
  local_backup: 'Backing up the database',
  drive_sync: 'Syncing Google Drive',
  drive_push: 'Updating Google Drive',
  drive_text: 'Reading Google Drive files',
  receipt: 'Reading receipts',
  receipt_email: 'Reading receipts',
  recipe_image: 'Finding recipe photos',
  meeting: 'Writing up meetings',
  recording: 'Transcribing recordings',
  auto_tags: 'Adding tags',
  notebook_cover: 'Drawing notebook covers',
  plant_look: 'Drawing plants',
  plant_care: 'Looking up plant care',
  gmail_sync: 'Reading new email',
  gmail_attachments: 'Reading attachments',
  calendar_sync: 'Syncing the calendar',
  contacts_sync: 'Syncing contacts',
  import_evernote: 'Importing from Evernote',
  drive_backup: 'Backing up to Google Drive',
}

/** What a kind of background work is called. One without a name here still reads as words. */
export const jobLabel = (type: string) => {
  const words = type.replaceAll('_', ' ')
  return LABELS[type] ?? words.charAt(0).toUpperCase() + words.slice(1)
}
