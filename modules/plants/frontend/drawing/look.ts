/**
 * What a kind of plant looks like, in the few words its drawing is made from. The server chooses them
 * (backend/looks.py, which must list the same ones; a test compares the two).
 */
export const WORDS = {
  habit: [
    'stalks',
    'trailing',
    'climbing',
    'tree',
    'bush',
    'stems',
    'rosette',
    'upright',
    'arching',
    'cane',
    'fronds',
    'column',
    'globe',
    'pads',
    'bulb',
  ],
  leaf: ['oval', 'round', 'heart', 'split', 'arrow', 'lobed', 'lance', 'fleshy', 'needle', 'bead', 'fingers'],
  size: ['small', 'medium', 'large'],
  height: ['low', 'middling', 'tall'],
  marking: ['plain', 'edged', 'striped', 'veined', 'spotted'],
  tone: ['green', 'dark', 'pale'],
  flower: ['none', 'daisy', 'star', 'spathe', 'orchid', 'tulip', 'trumpet', 'rose', 'spike', 'cluster', 'bells', 'fruit'],
  bloom: ['bright', 'white'],
} as const

export type Look = { [K in keyof typeof WORDS]: (typeof WORDS)[K][number] }
