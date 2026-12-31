/* The page as it looks, for a web clip: its HTML with the styles the browser worked out written onto each element,
 * so Harbour can keep the article's layout without the site's style sheets. Hidden elements are marked hidden.
 * Runs inside the page being clipped, from the bookmarklet and the Chrome extension, so it uses nothing from outside
 * this function and has no line comments (a bookmarklet is one line).
 * The Chrome extension keeps a copy at extension/chrome/snapshot.js; a test checks the two match. */
function harbourSnapshot() {
  var body = document.body;
  if (!body) return document.documentElement.outerHTML;
  var originals = [body].concat(Array.prototype.slice.call(body.querySelectorAll('*')));
  var copy = body.cloneNode(true);
  var copies = [copy].concat(Array.prototype.slice.call(copy.querySelectorAll('*')));
  var head = '<title>' + esc(document.title) + '</title>';
  var metas = document.head ? document.head.querySelectorAll('meta[name],meta[property],link[rel=canonical]') : [];
  for (var m = 0; m < metas.length; m++) head += metas[m].outerHTML;
  if (originals.length > 25000 || copies.length !== originals.length) {
    return '<html><head>' + head + '</head>' + body.outerHTML + '</html>';
  }
  var INHERITED = ['color', 'font-family', 'font-size', 'font-weight', 'font-style', 'line-height', 'text-align',
    'text-transform', 'letter-spacing', 'white-space', 'list-style-type'];
  var OWN = {
    'background-color': ['rgba(0, 0, 0, 0)', 'transparent'], 'text-decoration-line': ['none'], 'float': ['none'],
    'clear': ['none'], 'max-width': ['none'], 'vertical-align': ['baseline'], 'column-count': ['auto'],
    'border-radius': ['0px']
  };
  var FLEX = ['flex-direction', 'flex-wrap', 'justify-content', 'align-items', 'gap'];
  var INLINE = /^(A|SPAN|EM|STRONG|B|I|U|S|SMALL|IMG|CODE|ABBR|TIME|SUB|SUP|LABEL|FONT|CITE|Q|MARK|DEL|INS|KBD|BR|WBR)$/;
  var SIDES = ['top', 'right', 'bottom', 'left'];
  var seen = new Map();
  function esc(s) { return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;'); }
  function px(v) { return parseFloat(v) || 0; }
  function usualDisplay(el) {
    var t = el.tagName;
    if (t === 'LI') return 'list-item';
    if (t === 'TABLE') return 'table';
    if (t === 'TR') return 'table-row';
    if (t === 'TD' || t === 'TH') return 'table-cell';
    if (t === 'TBODY') return 'table-row-group';
    if (t === 'THEAD') return 'table-header-group';
    if (t === 'TFOOT') return 'table-footer-group';
    return INLINE.test(t) ? 'inline' : 'block';
  }
  for (var i = 0; i < originals.length; i++) {
    var el = originals[i], out = copies[i];
    if (el.namespaceURI !== 'http://www.w3.org/1999/xhtml') continue;
    var cs = getComputedStyle(el);
    var rect = el.getBoundingClientRect();
    var srOnly = cs.position === 'absolute' && rect.width <= 1 && rect.height <= 1;
    if (cs.display === 'none' || cs.visibility === 'hidden' || srOnly || cs.position === 'fixed') {
      out.setAttribute('hidden', '');
      continue;
    }
    var parent = seen.get(el.parentElement);
    var parentWidth = el.parentElement ? el.parentElement.getBoundingClientRect().width : rect.width;
    var vals = {}, style = '';
    for (var a = 0; a < INHERITED.length; a++) {
      var p = INHERITED[a], v = cs.getPropertyValue(p);
      vals[p] = v;
      if (!parent || parent[p] !== v) style += p + ':' + v + ';';
    }
    for (var o in OWN) {
      var ov = cs.getPropertyValue(o);
      if (OWN[o].indexOf(ov) < 0) style += o + ':' + ov + ';';
    }
    vals.display = cs.display;
    if (cs.display !== usualDisplay(el) && !/^table|contents/.test(cs.display)) style += 'display:' + cs.display + ';';
    if (/flex|grid/.test(cs.display)) {
      for (var f = 0; f < FLEX.length; f++) {
        var fv = cs.getPropertyValue(FLEX[f]);
        if (fv && fv !== 'normal' && fv !== 'nowrap' && fv !== 'row') style += FLEX[f] + ':' + fv + ';';
      }
      var cols = cs.getPropertyValue('grid-template-columns');
      if (/grid/.test(cs.display) && cols && cols !== 'none') {
        style += 'grid-template-columns:repeat(' + cols.trim().split(/\s+/).length + ',minmax(0,1fr));';
      }
    }
    for (var s = 0; s < SIDES.length; s++) {
      var side = SIDES[s];
      var bw = cs.getPropertyValue('border-' + side + '-width'), bs = cs.getPropertyValue('border-' + side + '-style');
      if (px(bw) > 0 && bs !== 'none' && bs !== 'hidden') {
        style += 'border-' + side + ':' + bw + ' ' + bs + ' ' + cs.getPropertyValue('border-' + side + '-color') + ';';
      }
      var pv = cs.getPropertyValue('padding-' + side);
      if (px(pv) > 0 && (px(pv) < 0.15 * parentWidth || side === 'top' || side === 'bottom')) style += 'padding-' + side + ':' + pv + ';';
    }
    var mt = cs.marginTop, mb = cs.marginBottom, ml = px(cs.marginLeft), mr = px(cs.marginRight);
    if (px(mt) > 0) style += 'margin-top:' + mt + ';';
    if (px(mb) > 0) style += 'margin-bottom:' + mb + ';';
    if (ml > 0 && Math.abs(ml - mr) < 2 && !(parent && /flex|grid/.test(parent.display))) style += 'margin-left:auto;margin-right:auto;';
    else {
      if (ml > 0 && ml < 0.15 * parentWidth) style += 'margin-left:' + ml + 'px;';
      if (mr > 0 && mr < 0.15 * parentWidth) style += 'margin-right:' + mr + 'px;';
    }
    var placed = cs.cssFloat !== 'none' || cs.display === 'inline-block' || (parent && /flex/.test(parent.display));
    if (el.tagName === 'IMG') {
      if (rect.width > 0 && rect.height > 0) {
        out.setAttribute('width', String(Math.round(rect.width)));
        out.setAttribute('height', String(Math.round(rect.height)));
      }
      if (el.currentSrc) out.setAttribute('src', el.currentSrc);
      out.removeAttribute('srcset');
      out.removeAttribute('loading');
    } else if (placed && parentWidth > 0 && rect.width > 0 && rect.width < parentWidth * 0.98) {
      style += 'width:' + Math.round(rect.width / parentWidth * 1000) / 10 + '%;';
    }
    seen.set(el, vals);
    out.setAttribute('style', style);
  }
  return '<html><head>' + head + '</head>' + copy.outerHTML + '</html>';
}
