import type { UrlTransform } from 'react-markdown'
import { LINK } from '../components/TextLinks'
import { phoneParts } from './phones'

export interface HastNode {
  type: string
  value?: string
  tagName?: string
  properties?: Record<string, unknown>
  children?: HastNode[]
}

/** Rehype plugin that makes links of the phone numbers in rendered Markdown. */
export function rehypePhones() {
  return (tree: HastNode) => {
    const walk = (node: HastNode) => {
      if (!node.children || node.tagName === 'a' || node.tagName === 'code') return
      node.children = node.children.flatMap((child): HastNode[] => {
        if (child.type !== 'text' || !child.value) {
          walk(child)
          return [child]
        }
        return phoneParts(child.value).map((p) =>
          typeof p === 'string'
            ? { type: 'text', value: p }
            : {
                type: 'element',
                tagName: 'a',
                properties: { href: p.href, dataPhone: true, className: LINK },
                children: [{ type: 'text', value: p.text }],
              },
        )
      })
    }
    walk(tree)
  }
}

/** Lets through the links `rehypePhones` made, whose number is there to read, and leaves the rest to `other`: a link the
 * text itself wrote could call a different number from the one it shows. */
export const phoneUrl =
  (other: UrlTransform): UrlTransform =>
  (url, key, node) =>
    node.properties.dataPhone ? url : other(url, key, node)
