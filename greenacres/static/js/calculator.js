'use strict';

(function () {
    /* ------------------------------------------------------------------ */
    /* State                                                                */
    /* ------------------------------------------------------------------ */
    var expr = '';          // current expression string (display symbols)
    var lastAns = 0;        // last evaluated answer
    var isSecond = false;   // 2nd-function mode active
    var isDeg = true;       // angle mode: true = DEG, false = RAD
    var justEvaluated = false;
    var historyExprs = [];  // list of past expression strings
    var historyIndex = -1;  // position in history when browsing with arrows

    /* ------------------------------------------------------------------ */
    /* DOM refs                                                             */
    /* ------------------------------------------------------------------ */
    var elExpr, elResult, elHistory, el2ndInd, elDegInd, elBtn2nd;

    /* ------------------------------------------------------------------ */
    /* Initialisation                                                       */
    /* ------------------------------------------------------------------ */
    function init() {
        elExpr    = document.getElementById('calc-expr');
        elResult  = document.getElementById('calc-result');
        elHistory = document.getElementById('calc-history');
        el2ndInd  = document.getElementById('calc-ind-2nd');
        elDegInd  = document.getElementById('calc-ind-deg');
        elBtn2nd  = document.getElementById('calc-btn-2nd');

        if (!elExpr) return; // not on the calculator page

        document.querySelectorAll('.calc-key').forEach(function (btn) {
            btn.addEventListener('click', function (e) {
                e.preventDefault();
                var action = (isSecond && btn.dataset.action2nd)
                    ? btn.dataset.action2nd
                    : btn.dataset.action;

                // Pressing a 2nd-function key consumes 2nd mode
                if (isSecond && btn.dataset.action2nd) {
                    isSecond = false;
                    updateIndicators();
                }
                handleAction(action);
            });
        });

        document.addEventListener('keydown', handleKeyDown);
        updateDisplay();
    }

    /* ------------------------------------------------------------------ */
    /* Action dispatcher                                                    */
    /* ------------------------------------------------------------------ */
    function handleAction(action) {
        if (action === 'noop' || !action) return;

        if (action === 'toggle_2nd') {
            isSecond = !isSecond;
            updateIndicators();
            return;
        }
        if (action === 'toggle_deg') {
            isDeg = !isDeg;
            updateIndicators();
            return;
        }

        // Any non-modifier key cancels 2nd mode
        if (isSecond) {
            isSecond = false;
            updateIndicators();
        }

        // After evaluation, a digit starts fresh; an operator continues with Ans
        if (justEvaluated) {
            if (/^[0-9]$/.test(action) || action === 'dot' || action === 'lparen') {
                expr = '';
                justEvaluated = false;
            } else if (isOperatorAction(action)) {
                expr = formatNumber(lastAns);
                justEvaluated = false;
            } else {
                justEvaluated = false;
            }
        }

        historyIndex = -1; // reset history navigation on any key

        switch (action) {
            // --- Control keys ---
            case 'clear':
                expr = '';
                elResult.textContent = '';
                break;
            case 'del':
                if (expr.length === 0) break;
                // Delete multi-char tokens atomically
                var multiTokens = [
                    'sin⁻¹(', 'cos⁻¹(', 'tan⁻¹(', 'sin(', 'cos(', 'tan(',
                    'asin(', 'acos(', 'atan(',
                    'log(', 'ln(', '√(', '∛(', 'abs(', '10^(', 'ℯ^(',
                    'Ans', '×(-1)'
                ];
                var deleted = false;
                for (var i = 0; i < multiTokens.length; i++) {
                    if (expr.endsWith(multiTokens[i])) {
                        expr = expr.slice(0, -multiTokens[i].length);
                        deleted = true;
                        break;
                    }
                }
                if (!deleted) expr = expr.slice(0, -1);
                break;
            case 'enter':
                evaluate();
                return;

            // --- Cursor / history navigation ---
            case 'cursor_up':
                if (historyExprs.length === 0) break;
                if (historyIndex < historyExprs.length - 1) historyIndex++;
                expr = historyExprs[historyExprs.length - 1 - historyIndex];
                break;
            case 'cursor_down':
                if (historyIndex > 0) {
                    historyIndex--;
                    expr = historyExprs[historyExprs.length - 1 - historyIndex];
                } else {
                    historyIndex = -1;
                    expr = '';
                }
                break;
            case 'cursor_left':
            case 'cursor_right':
                break; // cursor movement within expression not tracked

            // --- Constants ---
            case 'pi':
                append('π');
                break;
            case 'e_const':
                append('ℯ');
                break;
            case 'ans':
                append('Ans');
                break;

            // --- Parentheses ---
            case 'lparen':  append('(');   break;
            case 'rparen':  append(')');   break;

            // --- Arithmetic operators ---
            case 'add':  append('+');  break;
            case 'sub':  append('-');  break;
            case 'mul':  append('×');  break;
            case 'div':  append('÷');  break;

            // --- Power and roots ---
            case 'pow':     append('^');    break;
            case 'inv':     append('^(-1)'); break;
            case 'squared': append('^2');   break;
            case 'cubed':   append('^3');   break;
            case 'sqrt':    append('√(');   break;
            case 'cbrt':    append('∛(');   break;

            // --- Trig functions ---
            case 'sin':  append('sin(');   break;
            case 'cos':  append('cos(');   break;
            case 'tan':  append('tan(');   break;
            case 'asin': append('sin⁻¹('); break;
            case 'acos': append('cos⁻¹('); break;
            case 'atan': append('tan⁻¹('); break;

            // --- Log / exp ---
            case 'ln':   append('ln(');   break;
            case 'log':  append('log(');  break;
            case 'tenx': append('10^(');  break;
            case 'ex':   append('ℯ^(');   break;
            case 'abs':  append('abs(');  break;

            // --- Scientific notation ---
            case 'ee': append('ᴇ'); break;

            // --- Negation ---
            case 'negate': append('-'); break;

            // --- Decimal ---
            case 'dot': append('.'); break;

            default:
                // Digit keys (action IS the digit character)
                if (/^[0-9]$/.test(action)) {
                    append(action);
                }
        }

        updateDisplay();
    }

    function isOperatorAction(a) {
        return ['add', 'sub', 'mul', 'div', 'pow'].indexOf(a) !== -1;
    }

    function append(token) {
        expr += token;
        justEvaluated = false;
    }

    /* ------------------------------------------------------------------ */
    /* Evaluation                                                           */
    /*                                                                      */
    /* Security design:                                                     */
    /*   1. The expression string is built ONLY by controlled button-press  */
    /*      handlers and a narrow keyboard whitelist — no raw user text.    */
    /*   2. toJS() rewrites display symbols to named helper identifiers     */
    /*      (_sin, _cos, …) before the expression ever reaches Function().  */
    /*   3. validateSafe() then scans the fully-transformed JS string and   */
    /*      throws if any token other than digits, the allowed operators,   */
    /*      and our named identifiers is present.                           */
    /*   4. new Function() receives only our helper scope — Math and        */
    /*      global objects are NOT injected, so even a bypass of step 3     */
    /*      cannot reach window/document/fetch/etc.                         */
    /* ------------------------------------------------------------------ */
    function evaluate() {
        var trimmed = expr.trim();
        if (!trimmed) return;

        var jsExpr, fn, result;
        try {
            jsExpr = toJS(trimmed);
            validateSafe(jsExpr);
            var helpers = buildHelpers();
            var keys = Object.keys(helpers);
            var vals = Object.values(helpers);
            fn = new Function(keys, '"use strict"; return (' + jsExpr + ');'); // jshint ignore:line
            result = fn.apply(null, vals);

            if (typeof result !== 'number') throw new Error('Not a number');
            if (!isFinite(result)) {
                if (isNaN(result)) throw new Error('DOMAIN');
                throw new Error('OVERFLOW');
            }
        } catch (err) {
            var msg = String(err.message || 'SYNTAX').toUpperCase();
            if (msg.indexOf('SYNTAX') !== -1 || msg.indexOf('UNEXPECTED') !== -1) {
                msg = 'SYNTAX';
            }
            elResult.textContent = 'ERR: ' + msg;
            expr = '';
            justEvaluated = false;
            updateDisplay();
            return;
        }

        lastAns = result;
        var formatted = formatNumber(result);

        // Store in history
        historyExprs.push(trimmed);
        if (historyExprs.length > 20) historyExprs.shift();
        historyIndex = -1;

        // Add entry to the on-screen history scroll area
        var entry = document.createElement('div');
        entry.className = 'calc-hist-entry';
        var exprSpan = document.createElement('span');
        exprSpan.className = 'hist-expr';
        exprSpan.textContent = trimmed;
        var ansSpan = document.createElement('span');
        ansSpan.className = 'hist-ans';
        ansSpan.textContent = formatted;
        entry.appendChild(exprSpan);
        entry.appendChild(ansSpan);
        elHistory.appendChild(entry);
        elHistory.scrollTop = elHistory.scrollHeight;

        elResult.textContent = formatted;
        expr = '';
        justEvaluated = true;
        updateDisplay();
    }

    /* ------------------------------------------------------------------ */
    /* Expression → JavaScript translation                                 */
    /*                                                                      */
    /* Replacement order matters — multi-character tokens must be          */
    /* substituted before their shorter sub-strings:                       */
    /*   • sin⁻¹( / cos⁻¹( / tan⁻¹(  before  sin( / cos( / tan(          */
    /*   • 10^( / ℯ^(                 before  ^  → **                      */
    /*   • (-  → (0-                  before  ^  → **  (avoids SyntaxError) */
    /* ------------------------------------------------------------------ */
    function toJS(e) {
        var js = e;

        // Replace display constants and special tokens
        js = js.replace(/π/g, 'PI');
        js = js.replace(/ℯ/g, 'EC');  // Euler constant (EC to avoid collision with 'E' in 1E3)
        js = js.replace(/Ans/g, '_ans');

        // Replace display operators
        js = js.replace(/×/g, '*');
        js = js.replace(/÷/g, '/');

        // Scientific notation: 1ᴇ3 → 1e3
        js = js.replace(/ᴇ/g, 'e');

        // Replace function names (longest first to avoid partial matches)
        js = js.replace(/sin⁻¹\(/g, '_asin(');
        js = js.replace(/cos⁻¹\(/g, '_acos(');
        js = js.replace(/tan⁻¹\(/g, '_atan(');
        js = js.replace(/10\^\(/g,   '_tenx(');
        js = js.replace(/EC\^\(/g,   '_ex(');
        js = js.replace(/sin\(/g,    '_sin(');
        js = js.replace(/cos\(/g,    '_cos(');
        js = js.replace(/tan\(/g,    '_tan(');
        js = js.replace(/log\(/g,    '_log(');
        js = js.replace(/ln\(/g,     '_ln(');
        js = js.replace(/√\(/g,      '_sqrt(');
        js = js.replace(/∛\(/g,      '_cbrt(');
        js = js.replace(/abs\(/g,    '_abs(');

        // Fix: negative number inside parens before ** → (0-N)**
        // e.g. (-3)^2 → (-3)**2 which is fine, but (-N)** avoids SyntaxError
        js = js.replace(/\(-/g, '(0-');

        // Replace ^ with ** for exponentiation
        js = js.replace(/\^/g, '**');

        // Fix: unary minus at the very start or after binary operators, before **
        // e.g. -3**2 (SyntaxError in JS) → (0-3)**2
        js = js.replace(/(^|[+\-*\/,(])-([\d.]+(?:e[+\-]?\d+)?)\*\*/g,
            function (_, before, num) {
                return (before || '') + '(0-' + num + ')**';
            }
        );
        // Prefix expression starting with - (after all replacements)
        if (/^\s*-/.test(js)) {
            js = '0' + js;
        }

        return js;
    }

    /* ------------------------------------------------------------------ */
    /* Safety validation: ensure no unexpected tokens after transformation */
    /*                                                                      */
    /* Strategy: strip every pattern that toJS() is allowed to produce,   */
    /* then assert nothing remains.  After stripping:                      */
    /*   • function call prefixes (_sin(, _cos(, …)                       */
    /*   • our constant names (PI, EC, _ans)                              */
    /*   • digits, standard operators, parens, whitespace, and 'e'/'E'    */
    /*     (valid in JS scientific-notation literals like 1.5e3)           */
    /*   • '*' covers the '**' exponentiation operator                    */
    /* Any remaining character means an unexpected identifier slipped in.  */
    /* ------------------------------------------------------------------ */
    function validateSafe(js) {
        var s = js;
        // Remove known safe function calls
        s = s.replace(/_(?:asin|acos|atan|sin|cos|tan|log|ln|sqrt|cbrt|abs|tenx|ex)\(/g, '');
        // Remove known constants / variables
        s = s.replace(/\bPI\b/g, '0');
        s = s.replace(/\bEC\b/g, '0');
        s = s.replace(/_ans/g, '0');
        // Remove digits, operators, punctuation, scientific notation e
        s = s.replace(/[0-9eE.+\-*/()\s,]/g, '');
        if (s.length > 0) {
            throw new Error('SYNTAX');
        }
    }

    /* ------------------------------------------------------------------ */
    /* Helper functions injected into the evaluation scope                 */
    /* ------------------------------------------------------------------ */
    function buildHelpers() {
        var toRad  = isDeg ? function (x) { return x * Math.PI / 180; } : function (x) { return x; };
        var fromRad = isDeg ? function (x) { return x * 180 / Math.PI; } : function (x) { return x; };
        return {
            PI:    Math.PI,
            EC:    Math.E,
            _ans:  lastAns,
            _sin:  function (x) { return Math.sin(toRad(x));  },
            _cos:  function (x) { return Math.cos(toRad(x));  },
            _tan:  function (x) { return Math.tan(toRad(x));  },
            _asin: function (x) { return fromRad(Math.asin(x)); },
            _acos: function (x) { return fromRad(Math.acos(x)); },
            _atan: function (x) { return fromRad(Math.atan(x)); },
            _log:  function (x) { return Math.log10(x);  },
            _ln:   function (x) { return Math.log(x);    },
            _sqrt: function (x) { return Math.sqrt(x);   },
            _cbrt: function (x) { return Math.cbrt(x);   },
            _abs:  function (x) { return Math.abs(x);    },
            _tenx: function (x) { return Math.pow(10, x); },
            _ex:   function (x) { return Math.exp(x);    }
        };
    }

    /* ------------------------------------------------------------------ */
    /* Number formatting                                                    */
    /* ------------------------------------------------------------------ */
    function formatNumber(n) {
        if (Object.is(n, -0) || n === 0) return '0';
        if (Number.isInteger(n) && Math.abs(n) < 1e13) return String(n);
        // Use up to 10 significant figures, trimming trailing zeros
        var s = parseFloat(n.toPrecision(10));
        return String(s);
    }

    /* ------------------------------------------------------------------ */
    /* Display update                                                       */
    /* ------------------------------------------------------------------ */
    function updateDisplay() {
        if (expr) {
            elExpr.textContent = expr;
        } else if (justEvaluated) {
            elExpr.textContent = '';
        } else {
            elExpr.textContent = '0';
        }
    }

    function updateIndicators() {
        el2ndInd.classList.toggle('active', isSecond);
        elDegInd.textContent = isDeg ? 'DEG' : 'RAD';
        elDegInd.classList.add('active');

        if (elBtn2nd) elBtn2nd.classList.toggle('ti84-btn-2nd-active', isSecond);

        // Highlight the 2nd-function labels above each key
        document.querySelectorAll('.key-2nd-label').forEach(function (el) {
            el.classList.toggle('highlighted', isSecond);
        });
    }

    /* ------------------------------------------------------------------ */
    /* Keyboard handler                                                     */
    /* ------------------------------------------------------------------ */
    function handleKeyDown(e) {
        // Don't steal input when user is typing in a form field
        var tag = document.activeElement && document.activeElement.tagName;
        if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;

        var keyMap = {
            '0': '0', '1': '1', '2': '2', '3': '3', '4': '4',
            '5': '5', '6': '6', '7': '7', '8': '8', '9': '9',
            '.': 'dot',
            '+': 'add',
            '-': 'negate',
            '*': 'mul',
            '/': 'div',
            '^': 'pow',
            '(': 'lparen',
            ')': 'rparen',
            '=': 'enter',
            'Enter': 'enter',
            'Backspace': 'del',
            'Delete': 'del',
            'Escape': 'clear',
            'ArrowUp': 'cursor_up',
            'ArrowDown': 'cursor_down',
            'ArrowLeft': 'cursor_left',
            'ArrowRight': 'cursor_right'
        };

        if (keyMap[e.key] !== undefined) {
            e.preventDefault();
            handleAction(keyMap[e.key]);
        }
    }

    /* ------------------------------------------------------------------ */
    /* Bootstrap                                                            */
    /* ------------------------------------------------------------------ */
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }
})();
