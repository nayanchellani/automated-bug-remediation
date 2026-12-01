#!/usr/bin/env node
// AST Context Slicer for Triage snapshots.
// Reads JSON from stdin: { "filePath": "...", "code": "...", "line": 63 }
// Outputs JSON to stdout: { "enclosingSymbol": "...", "startLine": 61, "endLine": 65, "imports": ["..."] }

import fs from 'node:fs'
import path from 'node:path'
import { parse } from '@babel/parser'
import traverseModule from '@babel/traverse'

const traverse = traverseModule.default || traverseModule

function getPlugins(filePath) {
  const ext = path.extname(filePath || '').toLowerCase()
  const plugins = ['jsx', 'decorators-legacy', 'classProperties', 'dynamicImport', 'optionalChaining', 'nullishCoalescingOperator']
  if (ext === '.ts' || ext === '.tsx' || ext === '.mts' || ext === '.cts') {
    plugins.push('typescript')
  }
  return plugins
}

function describeNode(pathNode) {
  const node = pathNode.node
  if (node.id && node.id.name) return node.id.name
  if (node.key && node.key.name) return node.key.name

  const parent = pathNode.parentPath?.node
  if (parent) {
    if (parent.type === 'VariableDeclarator' && parent.id?.name) {
      return parent.id.name
    }
    if (parent.type === 'AssignmentExpression' && parent.left) {
      const left = parent.left
      if (left.type === 'Identifier') return left.name
      if (left.type === 'MemberExpression' && left.property?.name) {
        const obj = left.object?.name || ''
        return obj ? `${obj}.${left.property.name}` : left.property.name
      }
    }
    if (parent.type === 'CallExpression' && parent.callee) {
      const callee = parent.callee
      let calleeName = ''
      if (callee.type === 'Identifier') calleeName = callee.name
      else if (callee.type === 'MemberExpression' && callee.property?.name) {
        calleeName = callee.object?.name ? `${callee.object.name}.${callee.property.name}` : callee.property.name
      }
      const firstArg = parent.arguments?.[0]
      if (firstArg && firstArg.type === 'StringLiteral') {
        return `${calleeName}('${firstArg.value}')`
      }
      if (calleeName) return `${calleeName}(...)`
    }
  }
  return '<anonymous>'
}

function main() {
  const raw = fs.readFileSync(0, 'utf8')
  const { filePath, code, line } = JSON.parse(raw)
  const lines = code.split(/\r?\n/)

  let ast
  try {
    ast = parse(code, {
      sourceType: 'unambiguous',
      allowReturnOutsideFunction: true,
      errorRecovery: true,
      plugins: getPlugins(filePath),
    })
  } catch {
    process.stdout.write(JSON.stringify({ enclosingSymbol: null, startLine: null, endLine: null, imports: [] }))
    return
  }

  const imports = []
  let bestRange = null // { enclosingSymbol, startLine, endLine, span }

  traverse(ast, {
    ImportDeclaration(p) {
      if (p.node.loc) {
        const s = p.node.loc.start.line
        const e = p.node.loc.end.line
        imports.push(lines.slice(s - 1, e).join('\n'))
      }
    },
    VariableDeclaration(p) {
      if (p.parent.type === 'Program' && p.node.loc) {
        const s = p.node.loc.start.line
        const e = p.node.loc.end.line
        const text = lines.slice(s - 1, e).join('\n')
        if (text.includes('require(')) {
          imports.push(text)
        }
      }
    },
    'FunctionDeclaration|FunctionExpression|ArrowFunctionExpression|ClassMethod|ObjectMethod'(p) {
      if (!line || !p.node.loc) return
      const startLine = p.node.loc.start.line
      const endLine = p.node.loc.end.line
      if (line >= startLine && line <= endLine) {
        const span = endLine - startLine
        if (!bestRange || span < bestRange.span) {
          // If this is a callback in e.g. app.get('/route', ...), include the CallExpression's start/end if close
          let finalStart = startLine
          let finalEnd = endLine
          if (p.parentPath?.node?.type === 'CallExpression' && p.parentPath.node.loc) {
            finalStart = p.parentPath.node.loc.start.line
            finalEnd = p.parentPath.node.loc.end.line
          }
          bestRange = {
            enclosingSymbol: describeNode(p),
            startLine: finalStart,
            endLine: finalEnd,
            span,
          }
        }
      }
    },
  })

  process.stdout.write(JSON.stringify({
    enclosingSymbol: bestRange ? bestRange.enclosingSymbol : null,
    startLine: bestRange ? bestRange.startLine : null,
    endLine: bestRange ? bestRange.endLine : null,
    imports: imports.slice(0, 25),
  }))
}

main()
