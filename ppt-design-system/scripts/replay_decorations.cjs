/* Measure visible decorative vectors and undeclared circles in Chromium. */
function checkDecorations(slides) {
  const issues = [];
  const address = (slide, layer) => {
    const motif = layer.closest('.motif');
    return [slide.id, motif?.dataset.layer, layer.dataset.layer].filter(Boolean).join('/');
  };
  const visible = element => {
    if (getComputedStyle(element).visibility !== 'visible') return false;
    for (let parent = element; parent; parent = parent.parentElement) {
      const style = getComputedStyle(parent);
      if (style.display === 'none' || Number(style.opacity) === 0) return false;
    }
    return true;
  };
  const minStroke = path => {
    const style = getComputedStyle(path);
    if (!visible(path) || ['none', 'transparent'].includes(style.stroke) ||
        /^rgba\((?:[^,]*,){3}\s*0(?:\.0+)?\s*\)$|\/\s*0(?:\.0+)?%?\s*\)$/.test(style.stroke) ||
        Number(style.strokeOpacity) === 0) return Infinity;
    const stroke = parseFloat(style.strokeWidth);
    if (style.vectorEffect === 'non-scaling-stroke') return stroke;
    const matrix = path.getScreenCTM(), length = path.getTotalLength();
    if (!matrix || !length) return 0;
    const areaScale = Math.abs(matrix.a * matrix.d - matrix.b * matrix.c);
    let previous = path.getPointAtLength(0);
    let effective = Infinity;
    for (let i = 1; i <= 16; i++) {
      const point = path.getPointAtLength(length * i / 16);
      const x = point.x - previous.x, y = point.y - previous.y;
      const along = Math.hypot(matrix.a * x + matrix.c * y, matrix.b * x + matrix.d * y);
      effective = Math.min(effective, along ? stroke * areaScale * Math.hypot(x, y) / along : 0);
      previous = point;
    }
    return effective;
  };
  for (const slide of slides) {
    for (const vector of slide.querySelectorAll('svg.vector')) {
      for (const path of vector.querySelectorAll('path:not(defs *), line:not(defs *)')) {
        const size = minStroke(path);
        if (size < 1)
          issues.push(`[stroke_too_thin] ${address(slide, vector)}: rendered stroke ${size.toFixed(2)}px < 1.00px`);
      }
    }
    for (const layer of slide.querySelectorAll('.motif [data-shape="rect"][data-radius-cqw]')) {
      if (Number(layer.dataset.radiusCqw) < 15 || !visible(layer)) continue;
      const style = getComputedStyle(layer);
      const w = parseFloat(style.width), h = parseFloat(style.height), short = Math.min(w, h);
      if (!short) continue;
      const ratio = Math.max(w, h) / short;
      const radius = parseFloat(style.borderTopLeftRadius);
      const name = address(slide, layer);
      if (short <= 40 && ratio > 1.35)
        issues.push(`[dot_stretched] ${name}: aspect ${ratio.toFixed(2)} > 1.35; declare shape=ellipse`);
      else if (radius < .45 * short)
        issues.push(`[rounded_rect_deformed] ${name}: radius ${radius.toFixed(2)}px < 0.45 × ${short.toFixed(2)}px; declare shape=ellipse`);
    }
  }
  return issues;
}

module.exports = checkDecorations;
