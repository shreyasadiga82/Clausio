import { autocompletion, type CompletionContext } from '@codemirror/autocomplete'
import { HighlightStyle, StreamLanguage, syntaxHighlighting } from '@codemirror/language'
import { EditorView } from '@codemirror/view'
import { tags } from '@lezer/highlight'
import CodeMirror from '@uiw/react-codemirror'
import { useMemo } from 'react'
import { useClausio } from '../../context/ClausioContext'

const clausioDslStream = StreamLanguage.define({
  token(stream) {
    if (stream.eatSpace()) return null
    if (stream.match('#')) {
      stream.skipToEnd()
      return 'comment'
    }
    if (stream.match(/"([^"\\]|\\.)*"/)) return 'string'
    if (stream.match(/\b(?:rule|fact|priority|exception_of|source|doc|page)\b/)) return 'keyword'
    if (stream.match(/\b(?:IF|THEN|AND|NOT|between|and|is|count|sum|min|max|avg)\b/)) {
      return 'operatorKeyword'
    }
    if (stream.match(/-?\d+(?:\.\d+)?(?:%|\[[A-Za-z%]+\])?/)) return 'number'
    if (stream.match(/(?:>=|<=|==|!=|<|>)/)) return 'operator'
    if (stream.match(/[A-Z][A-Za-z0-9_]*/)) return 'variableName'
    if (stream.match(/[a-z_][a-z0-9_]*(?=\()/)) return 'function(variableName)'
    if (stream.match(/[a-z_][a-z0-9_]*/)) return 'atom'
    stream.next()
    return null
  },
})

const darkHighlight = HighlightStyle.define([
  { tag: tags.keyword, color: '#5EEAD4', fontWeight: '600' },
  { tag: tags.operatorKeyword, color: '#7DD3FC', fontWeight: '600' },
  { tag: tags.string, color: '#4ADE80' },
  { tag: tags.number, color: '#FBBF24' },
  { tag: tags.variableName, color: '#E4E4E7' },
  { tag: tags.function(tags.variableName), color: '#F5F5F7', fontWeight: '500' },
  { tag: tags.atom, color: '#B4B4BC' },
  { tag: tags.comment, color: '#8E8E98', fontStyle: 'italic' },
])

const lightHighlight = HighlightStyle.define([
  { tag: tags.keyword, color: '#0D9488', fontWeight: '600' },
  { tag: tags.operatorKeyword, color: '#0369A1', fontWeight: '600' },
  { tag: tags.string, color: '#15803D' },
  { tag: tags.number, color: '#B45309' },
  { tag: tags.variableName, color: '#0E0E11' },
  { tag: tags.function(tags.variableName), color: '#0E0E11', fontWeight: '600' },
  { tag: tags.atom, color: '#4A4A55' },
  { tag: tags.comment, color: '#6B6B76', fontStyle: 'italic' },
])

export function CodeEditor({
  value,
  onChange,
  predicates = [],
  height = '420px',
  readOnly = false,
}: {
  value: string
  onChange: (val: string) => void
  predicates?: string[]
  height?: string
  readOnly?: boolean
}) {
  const { theme } = useClausio()

  const extensions = useMemo(() => {
    const completions = [
      'rule ',
      'fact ',
      'priority=',
      'exception_of=',
      'source=""',
      'IF ',
      'THEN ',
      'AND ',
      'NOT ',
      'between ',
      ...predicates.map((p) => `${p}(S, )`),
    ]
    const completeFn = (ctx: CompletionContext) => {
      const word = ctx.matchBefore(/[A-Za-z_][A-Za-z0-9_]*/)
      if (!word || (word.from === word.to && !ctx.explicit)) return null
      return {
        from: word.from,
        options: completions.map((label) => ({ label, type: label.endsWith('(S, )') ? 'function' : 'keyword' })),
      }
    }
    const baseTheme = EditorView.theme({
      '&': {
        backgroundColor: 'var(--surface-2)',
        color: 'var(--text-1)',
        fontSize: '12.5px',
        fontFamily: 'var(--font-mono)',
      },
      '.cm-gutters': {
        backgroundColor: 'var(--surface-1)',
        color: 'var(--text-3)',
        borderRight: '1px solid var(--border)',
      },
      '.cm-activeLine': {
        backgroundColor: 'var(--accent-soft)',
      },
      '.cm-cursor': {
        borderLeftColor: 'var(--accent)',
      },
    })
    return [
      clausioDslStream,
      syntaxHighlighting(theme === 'dark' ? darkHighlight : lightHighlight),
      autocompletion({ override: [completeFn] }),
      baseTheme,
    ]
  }, [predicates, theme])

  return (
    <div className="overflow-hidden rounded-[12px] border border-[var(--border)]">
      <CodeMirror
        value={value}
        height={height}
        editable={!readOnly}
        extensions={extensions}
        onChange={onChange}
        basicSetup={{
          lineNumbers: true,
          highlightActiveLine: true,
          autocompletion: true,
        }}
      />
    </div>
  )
}
