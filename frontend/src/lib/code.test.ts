import { describe, expect, it } from 'vitest'
import { detectLanguage, formatCode, languageName, nextIndent, reindent } from './code'

describe('detectLanguage', () => {
  it('recognises common languages', () => {
    expect(detectLanguage('def greet(name):\n    print(f"Hello {name}")\n\nfor i in range(3):\n    greet(i)')).toBe('python')
    expect(detectLanguage('SELECT id, name FROM users WHERE age > 30 ORDER BY name;')).toBe('sql')
    expect(detectLanguage('{\n  "name": "harbour",\n  "version": "1.0.0",\n  "private": true\n}')).toBe('json')
    expect(detectLanguage('interface User {\n  id: string\n  age: number\n}\nconst u: User = { id: "a", age: 3 }')).toBe('typescript')
  })
  it.each([
    ['sql', 'select id from users where age > 30'],
    ['bash', 'cd ~/Sites && git pull\nfor f in *.txt; do echo "$f"; done'],
    ['css', '.card {\n  display: flex;\n  color: #333;\n}'],
    ['xml', '<div class="x">\n  <p>Hello</p>\n</div>'],
    ['go', 'package main\n\nimport "fmt"\n\nfunc main() {\n\tfmt.Println("hi")\n}'],
    ['rust', 'fn main() {\n    let x: i32 = 5;\n    println!("{}", x);\n}'],
    ['java', 'public class A {\n  public static void main(String[] args) {\n    System.out.println("hi");\n  }\n}'],
    ['yaml', 'name: build\non:\n  push:\n    branches: [main]'],
    ['javascript', 'const add = (a, b) => a + b\nconsole.log(add(1, 2))'],
    ['swift', 'let x = 5\nfunc greet(name: String) -> String {\n  return "Hi"\n}'],
    ['php', '<?php\necho "hi";'],
    ['ruby', 'class Dog\n  def bark\n    puts "woof"\n  end\nend'],
  ])('recognises %s', (language, code) => {
    expect(detectLanguage(code)).toBe(language)
  })
  it('leaves short or plain text alone', () => {
    expect(detectLanguage('Remember to buy milk and eggs tomorrow before the shop closes.')).toBeNull()
    expect(detectLanguage('hi')).toBeNull()
  })
})

describe('languageName', () => {
  it('maps fence names to the highlighter’s', () => {
    expect(languageName('ts')).toBe('typescript')
    expect(languageName('py')).toBe('python')
    expect(languageName('html')).toBe('xml')
    expect(languageName('nonsense')).toBeNull()
  })
})

describe('reindent', () => {
  it('turns four-space and tab indents into two', () => {
    expect(reindent('def f():\n    if x:\n        return 1\n')).toBe('def f():\n  if x:\n    return 1')
    expect(reindent('a:\n\tb:\n\t\tc')).toBe('a:\n  b:\n    c')
  })
  it('drops indent common to every line and trailing space', () => {
    expect(reindent('    x = 1   \n    y = 2')).toBe('x = 1\ny = 2')
  })
  it('leaves alignment it can’t read as steps', () => {
    expect(reindent('f(a,\n b)')).toBe('f(a,\n b)')
  })
})

describe('formatCode', () => {
  it('formats JavaScript with Prettier at two spaces', async () => {
    expect(await formatCode('function f(){\nif(a){return 1}\n}', 'javascript')).toBe('function f() {\n  if (a) {\n    return 1;\n  }\n}')
  })
  it('formats TypeScript, JSON and CSS', async () => {
    expect(await formatCode('const x:number=1', 'typescript')).toBe('const x: number = 1;')
    expect(await formatCode('{"a":[1,2]}', 'json')).toBe('{ "a": [1, 2] }')
    expect(await formatCode('a{color:red}', 'css')).toBe('a {\n  color: red;\n}')
  })
  it('falls back to re-indenting code Prettier can’t read', async () => {
    expect(await formatCode('function f() {\n    if (a) {', 'javascript')).toBe('function f() {\n  if (a) {')
  })
  it('re-indents other languages', async () => {
    expect(await formatCode('fn main() {\n    println!("hi");\n}', 'rust')).toBe('fn main() {\n  println!("hi");\n}')
  })
})

describe('nextIndent', () => {
  it('keeps the indent, one step more after an opener', () => {
    expect(nextIndent('  x = 1')).toBe('  ')
    expect(nextIndent('  if (a) {')).toBe('    ')
    expect(nextIndent('def f():')).toBe('  ')
  })
})
