const fs = require("node:fs");
const path = require("node:path");
const ts = require(require.resolve("typescript", { paths: [process.cwd()] }));

const paths = JSON.parse(fs.readFileSync(0, "utf8"));
const files = new Map(paths.map((file, index) => [
  `source${index}${path.extname(file)}`,
  fs.readFileSync(file, "utf8"),
]));
const options = { noResolve: true, noLib: true, types: [], jsx: ts.JsxEmit.Preserve };
const host = ts.createCompilerHost(options);
host.fileExists = name => files.has(name);
host.readFile = name => files.get(name);
host.directoryExists = () => false;
host.getSourceFile = (name, languageVersion) => {
  const text = files.get(name);
  return text === undefined ? undefined : ts.createSourceFile(name, text, languageVersion, true);
};
const program = ts.createProgram([...files.keys()], options, host);
const checker = program.getTypeChecker();

function declarationKind(node) {
  if (ts.isFunctionDeclaration(node)) return "function";
  if (ts.isClassDeclaration(node)) return "class";
  if (ts.isInterfaceDeclaration(node)) return "interface";
  if (ts.isTypeAliasDeclaration(node)) return "type_alias";
  if (ts.isEnumDeclaration(node)) return "enum";
  if (ts.isModuleDeclaration(node)) return "namespace";
  if (ts.isMethodDeclaration(node) || ts.isMethodSignature(node)) return "method";
  if (ts.isGetAccessorDeclaration(node) || ts.isSetAccessorDeclaration(node)) return "accessor";
  if (ts.isConstructorDeclaration(node)) return "constructor";
  if (ts.isVariableDeclaration(node) && node.initializer) {
    if (ts.isArrowFunction(node.initializer) || ts.isFunctionExpression(node.initializer)) return "function";
    if (ts.isClassExpression(node.initializer)) return "class";
  }
}

function callName(node) {
  const parts = [];
  while (ts.isPropertyAccessExpression(node)) {
    parts.push(node.name.text);
    node = node.expression;
  }
  if (!ts.isIdentifier(node)) return "<expression>";
  return [node.text, ...parts.reverse()].join(".");
}

function apiFeature(target) {
  if (!ts.isPropertyAccessExpression(target) || !ts.isIdentifier(target.expression)
      || checker.getSymbolAtLocation(target.expression)) return undefined;
  const receiver = target.expression.text;
  const method = target.name.text;
  if (receiver === "JSON") {
    if (method === "parse") return "deserialize_json";
    if (method === "stringify") return "serialize_json";
  }
  if (receiver === "localStorage" || receiver === "sessionStorage") {
    if (method === "getItem") return "read_stored_text";
    if (method === "setItem") return "replace_stored_text";
  }
}

function localSource(identifier, fn, allowDestructuring = true) {
  const declarations = checker.getSymbolAtLocation(identifier)?.declarations;
  if (declarations?.length !== 1) return undefined;
  let node = declarations[0];
  while (ts.isBindingElement(node)) {
    if (!allowDestructuring || node.initializer || node.dotDotDotToken) return undefined;
    node = node.parent.parent;
  }
  if (ts.isParameter(node) && node.parent === fn) return node;
  if (!ts.isVariableDeclaration(node) || !(node.parent.flags & ts.NodeFlags.Const)) return undefined;
  let scope = node.parent;
  while (scope && !ts.isFunctionLike(scope)) scope = scope.parent;
  return scope === fn ? node.initializer : undefined;
}

function regexHasCapture(literal, index) {
  const end = literal.lastIndexOf("/");
  if (!Number.isInteger(index) || index < 1 || literal.slice(end + 1).includes("v")) return false;
  let inClass = false;
  for (let i = 1; i < end; i++) {
    const token = literal[i];
    if (token === "\\") i++;
    else if (token === "[") inClass = true;
    else if (token === "]") inClass = false;
    else if (!inClass && token === "(" && (literal[i + 1] !== "?"
        || (literal[i + 2] === "<" && !/[=!]/.test(literal[i + 3])))) {
      if (--index === 0) return true;
    }
  }
  return false;
}

function urlPart(node, fn, depth) {
  if (depth <= 0) return undefined;
  const part = child => urlPart(child, fn, depth - 1);
  if (ts.isParameter(node)) return "input";
  if (ts.isStringLiteralLike(node) || ts.isNumericLiteral(node)) return "literal";
  if (ts.isIdentifier(node)) {
    const source = localSource(node, fn);
    return source && part(source);
  }
  if (ts.isParenthesizedExpression(node)) return part(node.expression);
  if (ts.isPropertyAccessExpression(node)) return part(node.expression);
  if (ts.isElementAccessExpression(node) && ts.isNumericLiteral(node.argumentExpression)) {
    const base = ts.isIdentifier(node.expression) ? localSource(node.expression, fn, false) : node.expression;
    if (base && ts.isCallExpression(base) && ts.isPropertyAccessExpression(base.expression)
        && base.expression.name.text === "match" && base.arguments.length === 1
        && ts.isRegularExpressionLiteral(base.arguments[0])) {
      return regexHasCapture(base.arguments[0].text, Number(node.argumentExpression.text))
        && !base.arguments[0].text.slice(base.arguments[0].text.lastIndexOf("/") + 1).includes("g")
        && part(base.expression.expression) === "input" ? "capture" : undefined;
    }
    return part(node.expression);
  }
  if (ts.isConditionalExpression(node)) {
    return combinedUrlParts([part(node.whenTrue), part(node.whenFalse)]);
  }
  if (ts.isTemplateExpression(node)) {
    return combinedUrlParts(node.templateSpans.map(span => part(span.expression)));
  }
  if (ts.isCallExpression(node)) {
    const target = node.expression;
    if (ts.isIdentifier(target) && target.text === "encodeURIComponent" && !checker.getSymbolAtLocation(target)
        && node.arguments.length === 1) return part(node.arguments[0]);
    if (ts.isPropertyAccessExpression(target) && target.name.text === "replace"
        && node.arguments.length === 2
        && (ts.isRegularExpressionLiteral(node.arguments[0]) || ts.isStringLiteralLike(node.arguments[0]))
        && ts.isStringLiteralLike(node.arguments[1])) return part(target.expression);
  }
}

function combinedUrlParts(parts) {
  if (parts.includes(undefined)) return undefined;
  if (parts.includes("capture")) return "capture";
  return parts.includes("input") ? "input" : "literal";
}

function returnedUrlFeature(expression, fn) {
  if (!ts.isTemplateExpression(expression) || !/^https?:\/\//i.test(expression.head.text)) return undefined;
  const parts = expression.templateSpans.map(span => urlPart(span.expression, fn, 12));
  if (parts.includes("capture")) return "rewrite_url_from_capture";
  if (combinedUrlParts(parts) === "input") return "assemble_url_from_parts";
}

function findOwned(node, predicate) {
  if (ts.isFunctionLike(node) || ts.isClassDeclaration(node) || ts.isClassExpression(node)) return undefined;
  return predicate(node) ? node : ts.forEachChild(node, child => findOwned(child, predicate));
}

function binding(node) {
  node = ts.skipOuterExpressions(node, ts.OuterExpressionKinds.Parentheses | ts.OuterExpressionKinds.Assertions);
  return ts.isIdentifier(node) ? checker.getSymbolAtLocation(node) : undefined;
}

function dottedLookup(loop, fn) {
  if (!ts.isVariableDeclarationList(loop.initializer) || !(loop.initializer.flags & ts.NodeFlags.Const)
      || loop.initializer.declarations.length !== 1) return undefined;
  const key = binding(loop.initializer.declarations[0].name);
  const split = ts.isIdentifier(loop.expression) ? localSource(loop.expression, fn, false) : loop.expression;
  if (!key || !split || !ts.isCallExpression(split) || !ts.isPropertyAccessExpression(split.expression)
      || split.expression.name.text !== "split" || split.arguments.length !== 1
      || !ts.isStringLiteralLike(split.arguments[0]) || split.arguments[0].text !== ".") return undefined;
  return findOwned(loop.statement, node => {
    if (!ts.isBinaryExpression(node) || node.operatorToken.kind !== ts.SyntaxKind.EqualsToken
        || !ts.isElementAccessExpression(node.right)) return false;
    const cursor = binding(node.left);
    return !!cursor && binding(node.right.expression) === cursor && binding(node.right.argumentExpression) === key;
  });
}

function replacesFromCapture(call) {
  if (!ts.isPropertyAccessExpression(call.expression) || call.expression.name.text !== "replace"
      || call.arguments.length !== 2) return false;
  const [pattern, callback] = call.arguments;
  if (!ts.isRegularExpressionLiteral(pattern) || !regexHasCapture(pattern.text, 1)
      || !(ts.isArrowFunction(callback) || ts.isFunctionExpression(callback))
      || callback.parameters.length < 2) return false;
  const key = binding(callback.parameters[1].name);
  if (!key) return false;
  function readsKey(expr, depth) {
    return !!findOwned(expr, node => {
      if (ts.isElementAccessExpression(node) && binding(node.argumentExpression) === key) return true;
      if (!depth || !ts.isIdentifier(node)) return false;
      const source = localSource(node, callback, false);
      return !!source && !ts.isParameter(source) && readsKey(source, depth - 1);
    });
  }
  return ts.isBlock(callback.body)
    ? !!findOwned(callback.body, node => ts.isReturnStatement(node) && !!node.expression && readsKey(node.expression, 4))
    : readsKey(callback.body, 4);
}

function* booleanTerms(node) {
  if (ts.isParenthesizedExpression(node)) yield* booleanTerms(node.expression);
  else if (ts.isBinaryExpression(node) && (node.operatorToken.kind === ts.SyntaxKind.BarBarToken
      || node.operatorToken.kind === ts.SyntaxKind.AmpersandAmpersandToken)) {
    yield* booleanTerms(node.left);
    yield* booleanTerms(node.right);
  } else yield node;
}

const boundOperators = new Set([
  ts.SyntaxKind.LessThanToken, ts.SyntaxKind.LessThanEqualsToken,
  ts.SyntaxKind.GreaterThanToken, ts.SyntaxKind.GreaterThanEqualsToken,
]);

function gridChecks(loop) {
  if (!ts.isBlock(loop.statement)) return undefined;
  const bounds = new Map();
  for (const statement of loop.statement.statements) {
    if (!ts.isIfStatement(statement) || statement.elseStatement) continue;
    const body = statement.thenStatement;
    const reject = ts.isBlock(body) && body.statements.length === 1 ? body.statements[0] : body;
    if (!ts.isReturnStatement(reject) || reject.expression?.kind !== ts.SyntaxKind.FalseKeyword) continue;
    const terms = [...booleanTerms(statement.expression)];
    for (const term of terms) {
      if (!ts.isElementAccessExpression(term) || !ts.isElementAccessExpression(term.expression)) continue;
      const row = binding(term.expression.argumentExpression);
      const col = binding(term.argumentExpression);
      if (row && col && row !== col && bounds.has(row) && bounds.has(col)) {
        return [bounds.get(row), bounds.get(col), term];
      }
    }
    for (const term of terms) {
      if (!ts.isBinaryExpression(term) || !boundOperators.has(term.operatorToken.kind)) continue;
      const left = binding(term.left);
      if (left) bounds.set(left, term);
    }
  }
}

const includeSourceIdentifiers = process.argv.includes("--source-identifiers");

function functionFeatures(source, declaration, identifiers) {
  const fn = ts.isVariableDeclaration(declaration) ? declaration.initializer : declaration;
  if (!fn || !ts.isFunctionLike(fn) || !fn.body) return undefined;
  const features = {};
  function add(feature, node) {
    (features[feature] ??= []).push(source.getLineAndCharacterOfPosition(node.getStart(source)).line + 1);
  }
  function addReturn(expression, node) {
    add("return_value", node);
    const url = returnedUrlFeature(expression, fn);
    if (url) add(url, expression);
  }
  function visit(node, inType = false) {
    if (ts.isFunctionLike(node) || ts.isClassDeclaration(node) || ts.isClassExpression(node)) return;
    const typeOnly = inType || ts.isTypeNode(node);
    if (identifiers && !typeOnly && ts.isIdentifier(node)) identifiers.add(node.text);
    if (ts.isForStatement(node) || ts.isForInStatement(node) || ts.isForOfStatement(node)
        || ts.isWhileStatement(node) || ts.isDoStatement(node)) {
      add("iterate", node);
      if (ts.isForOfStatement(node)) {
        const lookup = dottedLookup(node, fn);
        if (lookup) {
          add("walk_dotted_key", node);
          add("walk_dotted_key", lookup);
        }
      }
      if (ts.isForStatement(node) || ts.isForOfStatement(node) || ts.isWhileStatement(node)) {
        for (const evidence of gridChecks(node) ?? []) add("test_grid_occupancy", evidence);
      }
    }
    else if (ts.isIfStatement(node) || ts.isConditionalExpression(node) || ts.isSwitchStatement(node)) add("branch", node);
    else if (ts.isReturnStatement(node) && node.expression) addReturn(node.expression, node);
    else if (ts.isAwaitExpression(node)) add("await_result", node);
    else if (ts.isYieldExpression(node) && node.expression) add("yield_value", node);
    else if (ts.isThrowStatement(node)) add("raise_error", node);
    else if (ts.isTemplateExpression(node)) add("interpolate_text", node);
    else if (ts.isCallExpression(node)) {
      const feature = apiFeature(node.expression);
      if (feature) add(feature, node);
      if (replacesFromCapture(node)) add("substitute_capture_lookup", node);
    }
    else if ((ts.isPostfixUnaryExpression(node) || ts.isPrefixUnaryExpression(node))
        && node.operator === ts.SyntaxKind.PlusPlusToken) add("increment_one", node);
    else if (ts.isBinaryExpression(node)) {
      switch (node.operatorToken.kind) {
        case ts.SyntaxKind.PlusEqualsToken:
          add(ts.isNumericLiteral(node.right) && Number(node.right.text) === 1 ? "increment_one" : "add_update", node);
          break;
        case ts.SyntaxKind.AsteriskEqualsToken: add("multiply_update", node); break;
        case ts.SyntaxKind.PercentToken:
        case ts.SyntaxKind.PercentEqualsToken: add("remainder", node); break;
        case ts.SyntaxKind.SlashToken:
        case ts.SyntaxKind.SlashEqualsToken: add("divide", node); break;
      }
    }
    ts.forEachChild(node, child => visit(child, typeOnly));
  }
  if (ts.isArrowFunction(fn) && !ts.isBlock(fn.body)) addReturn(fn.body, fn.body);
  visit(fn.body);
  return features;
}

function extract(source) {
  if (program.getSyntacticDiagnostics(source).length) return { parse_status: "unparsed" };
  const symbols = [];
  const indices = new Map();
  const references = [];
  function visit(node) {
    const kind = declarationKind(node);
    if (kind) {
      const name = kind === "constructor" ? "constructor"
        : node.name && (ts.isIdentifier(node.name) || ts.isPrivateIdentifier(node.name))
          ? node.name.text : null;
      if (name) {
        const declaration = ts.isVariableDeclaration(node) && ts.isVariableStatement(node.parent.parent)
          && node.parent.declarations[0] === node ? node.parent.parent : node;
        const start = declaration.getStart(source);
        const end = Math.max(start, node.getEnd() - 1);
        const identifiers = includeSourceIdentifiers ? new Set() : undefined;
        const features = functionFeatures(source, node, identifiers);
        indices.set(node, symbols.length);
        symbols.push({
          name,
          kind,
          start_line: source.getLineAndCharacterOfPosition(start).line + 1,
          end_line: source.getLineAndCharacterOfPosition(end).line + 1,
          functional_evidence: features,
          source_identifiers: identifiers && features ? [...identifiers].sort() : undefined,
        });
      }
    }
    const module = ts.isImportDeclaration(node) || ts.isExportDeclaration(node) ? node.moduleSpecifier
      : ts.isImportEqualsDeclaration(node) && ts.isExternalModuleReference(node.moduleReference)
        ? node.moduleReference.expression : undefined;
    const line = () => source.getLineAndCharacterOfPosition(node.getStart(source)).line + 1;
    if (module && ts.isStringLiteral(module)) {
      references.push({ kind: "imports", reference: module.text, line: line(), target_symbol: null });
    } else if (ts.isCallExpression(node)) {
      const declarations = ts.isIdentifier(node.expression) ? checker.getSymbolAtLocation(node.expression)?.declarations : undefined;
      const binding = declarations?.length === 1 ? declarations[0] : undefined;
      const target = binding && binding.getSourceFile() === source && ts.isVariableDeclaration(binding)
        && ts.isVariableDeclarationList(binding.parent) && (binding.parent.flags & ts.NodeFlags.Const)
        && declarationKind(binding) === "function" ? binding : null;
      references.push({ kind: "calls", reference: callName(node.expression), line: line(), target });
    }
    ts.forEachChild(node, visit);
  }
  visit(source);
  return { symbols, references: references.map(({ target, ...reference }) =>
    target === undefined ? reference : { ...reference, target_symbol: indices.get(target) ?? null }) };
}

process.stdout.write(JSON.stringify([...files.keys()].map(name => extract(program.getSourceFile(name)))));
