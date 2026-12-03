const NS = "http://www.w3.org/2000/svg";

/** A self-contained SVG: replace HTML foreignObject labels with native SVG text.
 * This also keeps PNG canvas export origin-clean (no HTML/foreignObject rasterization).
 */
export function snapshotMindmap(source: SVGSVGElement): string {
  const group = source.querySelector("g");
  if (!group) throw new Error("导图尚未准备好，请稍后重试。");
  const box = group.getBBox();
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("xmlns", NS);
  svg.setAttribute("width", String(Math.ceil(box.width + 48)));
  svg.setAttribute("height", String(Math.ceil(box.height + 48)));
  svg.setAttribute("viewBox", `${box.x - 24} ${box.y - 24} ${box.width + 48} ${box.height + 48}`);
  const background = document.createElementNS(NS, "rect");
  background.setAttribute("x", String(box.x - 24));
  background.setAttribute("y", String(box.y - 24));
  background.setAttribute("width", "100%");
  background.setAttribute("height", "100%");
  background.setAttribute("fill", "#fffaf5");
  svg.append(background);
  const clone = group.cloneNode(true) as SVGGElement;
  clone.removeAttribute("transform");
  const original = [group, ...group.querySelectorAll("*")];
  const copies = [clone, ...clone.querySelectorAll("*")];
  original.forEach((element, i) => {
    const style = getComputedStyle(element);
    for (const key of ["fill", "stroke", "stroke-width", "opacity", "font-family", "font-size", "font-weight"]) {
      (copies[i] as SVGElement).style.setProperty(key, style.getPropertyValue(key));
    }
  });
/** Preserve browser line boxes instead of wrapping text again with canvas metrics. */
  const labels = [...group.querySelectorAll("foreignObject")];
  [...clone.querySelectorAll("foreignObject")].forEach((foreign, index) => {
    const originalLabel = labels[index];
    const html = originalLabel.querySelector("div");
    const style = getComputedStyle(html ?? originalLabel);
    const size = parseFloat(style.fontSize) || 14;
    const lineHeight = parseFloat(style.lineHeight) || size * 1.45;
    const bounds = originalLabel.getBoundingClientRect();
    const matrix = originalLabel.getScreenCTM();
    const scale = matrix ? Math.hypot(matrix.a, matrix.b) : 1;
    if (!scale) throw new Error("导图布局尚未稳定，请稍后重试。");
    const text = document.createElementNS(NS, "text");
    const x = Number(foreign.getAttribute("x")) || 0;
    const y = Number(foreign.getAttribute("y")) || 0;
    text.setAttribute("fill", style.color);
    text.setAttribute("font-family", style.fontFamily);
    text.setAttribute("font-size", String(size));
    text.setAttribute("font-weight", style.fontWeight);
    // Range reports the actual rendered character boxes, including bold headings,
    // browser font fallback, word wrapping and the current zoom transform.
    const lines: { top: number; left: number; value: string; right: number }[] = [];
    const walker = document.createTreeWalker(html ?? originalLabel, NodeFilter.SHOW_TEXT);
    let node: Node | null;
    while ((node = walker.nextNode())) {
      const value = node.textContent ?? "";
      for (let offset = 0; offset < value.length;) {
        const char = String.fromCodePoint(value.codePointAt(offset)!);
        const range = document.createRange();
        range.setStart(node, offset); range.setEnd(node, offset + char.length);
        offset += char.length;
        const rect = range.getBoundingClientRect();
        if (!rect.height || !rect.width || char === "\n") continue;
        let line = lines.find(item => Math.abs(item.top - rect.top) < Math.max(2, size * scale * 0.45));
        if (!line) {
          line = { top: rect.top, left: rect.left, value: "", right: rect.left };
          lines.push(line);
        }
        line.value += char; line.right = rect.right;
      }
    }
    lines.sort((a, b) => a.top - b.top);
    lines.forEach((line, row) => {
      const span = document.createElementNS(NS, "tspan");
      span.setAttribute("x", String(x + (line.left - bounds.left) / scale));
      span.setAttribute("y", String(y + size + row * lineHeight));
      span.setAttribute("textLength", String(Math.max(1, (line.right - line.left) / scale)));
      span.setAttribute("lengthAdjust", "spacingAndGlyphs");
      span.textContent = line.value;
      text.append(span);
    });
    foreign.replaceWith(text);
  });
  svg.append(clone);
  return new XMLSerializer().serializeToString(svg);
}

function save(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url; link.download = name; link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export async function downloadMindmap(svg: SVGSVGElement, format: "svg" | "png") {
  await document.fonts.ready;
  const markup = snapshotMindmap(svg);
  const blob = new Blob([markup], { type: "image/svg+xml;charset=utf-8" });
  if (format === "svg") { save(blob, "学习导图.svg"); return; }
  {
    const image = new Image();
    // The app CSP permits data: images, but deliberately does not allow blob: images.
    image.src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(markup)}`;
    await image.decode();
    // Cap the canvas to avoid browser memory exhaustion on large maps.
    const scale = Math.min(2, 8192 / image.width, 8192 / image.height,
      Math.sqrt(24_000_000 / (image.width * image.height)));
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.ceil(image.width * scale));
    canvas.height = Math.max(1, Math.ceil(image.height * scale));
    const context = canvas.getContext("2d");
    if (!context) throw new Error("当前浏览器不支持 PNG 导出。");
    context.drawImage(image, 0, 0, canvas.width, canvas.height);
    const png = await new Promise<Blob>((resolve, reject) => canvas.toBlob(
      value => value ? resolve(value) : reject(new Error("PNG 生成失败，请尝试 SVG。")), "image/png"));
    save(png, "学习导图.png");
  }
}
