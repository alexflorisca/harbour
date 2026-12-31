import type { FileRef, Item } from '../../api'

/** A recording rather than a document: shown with a player and its transcript. */
export const isMedia = (f: FileRef) =>
  f.mime.startsWith('audio/') || f.mime.startsWith('video/') || /\.(m4a|mp3|wav|webm|ogg|opus|flac)$/i.test(f.filename)

/** The copy of a file to show or save: OCR keeps one of a scan, under the same name, whose text can be searched. */
export const readable = (item: Item, file: FileRef) =>
  item.files.find((f) => f.role === 'searchable' && f.filename === file.filename) ?? file
