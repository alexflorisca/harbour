/** An id nothing else has, as the server makes them. Not crypto.randomUUID, which browsers keep from a page opened over plain
 * http, as Harbour is at an address in the home. */
export const newId = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, '0')).join('')
