(() => {
  'use strict';

  const SVG_NS = 'http://www.w3.org/2000/svg';
  const STAGE_W = 1700;
  const STAGE_H = 760;

  function svgEl(tag, attrs, text) {
    const n = document.createElementNS(SVG_NS, tag);
    if (attrs) {
      for (const [k, v] of Object.entries(attrs)) {
        n.setAttribute(k, String(v));
      }
    }
    if (text != null) n.textContent = String(text);
    return n;
  }

  function toneColor(tone, fallback) {
    return (tone && TONE[tone]) || fallback || 'var(--cy)';
  }

  function sceneDuration(S) {
    if (S && typeof S.ve === 'number' && typeof S.a === 'number') {
      return Math.max(2, S.ve - S.a);
    }
    if (S && typeof S.b === 'number' && typeof S.a === 'number') {
      return Math.max(2, S.b - S.a);
    }
    return 8;
  }

  function resolveCue(S, val) {
    if (typeof val === 'number' && Number.isFinite(val)) return val;
    if (typeof val === 'string' && val.trim() && typeof cue === 'function' && typeof TLW !== 'undefined' && TLW) {
      const t = cue(S, val);
      if (typeof t === 'number' && Number.isFinite(t)) return t;
    }
    return null;
  }

  function resolveItemTime(S, item, i, n) {
    if (item && typeof item._t === 'number') return itemT(S, item, i, n);
    if (item && item.at != null) {
      const c = resolveCue(S, item.at);
      if (c != null) return c;
    }
    return itemT(S, item, i, n);
  }

  function mod1(x) {
    return ((x % 1) + 1) % 1;
  }

  function cubicPoint(p0, p1, p2, p3, t) {
    const mt = 1 - t;
    const mt2 = mt * mt;
    const t2 = t * t;
    const a = mt2 * mt;
    const b = 3 * mt2 * t;
    const c = 3 * mt * t2;
    const d = t2 * t;
    return [
      a * p0[0] + b * p1[0] + c * p2[0] + d * p3[0],
      a * p0[1] + b * p1[1] + c * p2[1] + d * p3[1],
    ];
  }

  function makeRoot() {
    const d = el('div', 'scene');
    d.style.background = 'transparent';
    d.style.color = 'var(--tx)';
    d.style.width = STAGE_W + 'px';
    d.style.height = STAGE_H + 'px';
    d.style.overflow = 'hidden';
    return d;
  }

  function makeTitle(parent, text) {
    const t = teachText(
      parent,
      text || '',
      'position:absolute;left:0;top:0;width:1700px;height:64px;display:flex;align-items:center;' +
      'font:800 46px/1.15 Inter,sans-serif;color:var(--tx);white-space:nowrap;overflow:hidden;text-overflow:ellipsis'
    );
    return t;
  }

  /* ──────────────────────────────────────────────────────────────────────────
   * 1) K.shrink
   * Params: { title, sizes:[535,268,134,67,33,26], final:1, label, at, finalAt }
   * ────────────────────────────────────────────────────────────────────────── */
  K.shrink = (p, S) => {
    const d = makeRoot();
    const titleEl = makeTitle(d, p.title || '');

    const rawSizes = Array.isArray(p.sizes) && p.sizes.length
      ? p.sizes.map(v => Math.max(1, Math.round(Number(v) || 1)))
      : [535, 268, 134, 67, 33, 26];
    const finalCount = Math.max(1, Math.round(p.final != null ? Number(p.final) : 1));
    const stages = rawSizes.slice();
    if (stages[stages.length - 1] !== finalCount) {
      stages.push(finalCount);
    }
    const maxCount = Math.max(1, ...stages);
    const dur = sceneDuration(S);

    const tStart = (typeof p._t === 'number' ? p._t : resolveCue(S, p.at)) ?? Math.min(0.8, dur * 0.08);
    const tFinalRaw = (typeof p._finalT === 'number' ? p._finalT : resolveCue(S, p.finalAt))
      ?? Math.max(tStart + 1.5, dur * 0.78);
    const tFinal = Math.max(tStart + 0.8, tFinalRaw);

    const stepCount = Math.max(1, stages.length - 1);
    const stageTimes = stages.map((_, idx) => {
      if (idx === 0) return tStart;
      if (idx === stages.length - 1) return tFinal;
      return tStart + (idx / stepCount) * (tFinal - tStart);
    });

    // Left panel: dot grid SVG (1100 x 660)
    const GRID_W = 1100;
    const GRID_H = 660;
    const PAD_X = 40;
    const PAD_Y = 38;
    const INNER_W = GRID_W - PAD_X * 2;
    const INNER_H = GRID_H - PAD_Y * 2;

    const svg = svgEl('svg', {
      viewBox: `0 0 ${GRID_W} ${GRID_H}`,
      width: GRID_W,
      height: GRID_H,
    });
    svg.style.cssText = 'position:absolute;left:0;top:84px;overflow:hidden';
    d.append(svg);

    // Subtle container frame
    svg.append(svgEl('rect', {
      x: 2, y: 2, width: GRID_W - 4, height: GRID_H - 4, rx: 22,
      fill: 'var(--line)', 'fill-opacity': 0.16,
      stroke: 'var(--line)', 'stroke-width': 2.5,
    }));

    // Clip path inside container so zoomed dots never clip awkwardly over border
    const defs = svgEl('defs');
    const clipId = 'shrink-clip-' + (S && S.i != null ? S.i : 0);
    const clipPath = svgEl('clipPath', { id: clipId });
    clipPath.append(svgEl('rect', { x: 8, y: 8, width: GRID_W - 16, height: GRID_H - 16, rx: 18 }));
    defs.append(clipPath);
    svg.append(defs);

    const viewport = svgEl('g', { 'clip-path': `url(#${clipId})` });
    svg.append(viewport);

    const zoomGroup = svgEl('g');
    viewport.append(zoomGroup);

    // Compute exact rectangular grid for maxCount dots
    const aspect = INNER_W / INNER_H;
    const cols = Math.max(1, Math.ceil(Math.sqrt(maxCount * aspect)));
    const rows = Math.max(1, Math.ceil(maxCount / cols));
    const cellW = INNER_W / cols;
    const cellH = INNER_H / rows;
    const baseR = cl(Math.min(cellW, cellH) * 0.34, 3.2, 16);

    const centerC = (cols - 1) / 2;
    const centerR = (rows - 1) / 2;

    // Generate all grid coordinates and sort by distance from center so survivors stay centered
    const coords = [];
    for (let r = 0; r < rows; r++) {
      for (let c = 0; c < cols; c++) {
        if (coords.length >= maxCount) break;
        const x = PAD_X + (c + 0.5) * cellW;
        const y = PAD_Y + (r + 0.5) * cellH;
        const dist = Math.hypot((c - centerC) / Math.max(1, cols), (r - centerR) / Math.max(1, rows));
        coords.push({ x, y, dist, r, c });
      }
    }
    coords.sort((a, b) => (a.dist - b.dist) || (a.r - b.r) || (a.c - b.c));

    // Target center (position of dot 0, the final surviving dot)
    const focusX = coords[0].x;
    const focusY = coords[0].y;

    // Concentric pulse rings + crosshair locked onto the final surviving dot
    const targetGroup = svgEl('g', { opacity: 0 });
    const crossH = svgEl('line', {
      x1: focusX - 88, y1: focusY, x2: focusX + 88, y2: focusY,
      stroke: 'var(--red)', 'stroke-width': 2, 'stroke-dasharray': '8 8', opacity: 0.55,
    });
    const crossV = svgEl('line', {
      x1: focusX, y1: focusY - 88, x2: focusX, y2: focusY + 88,
      stroke: 'var(--red)', 'stroke-width': 2, 'stroke-dasharray': '8 8', opacity: 0.55,
    });
    const pulseRings = [0, 1, 2].map(() => svgEl('circle', {
      cx: focusX, cy: focusY, r: baseR * 2,
      fill: 'none', stroke: 'var(--red)', 'stroke-width': 2.5, opacity: 0,
    }));
    targetGroup.append(crossH, crossV, ...pulseRings);
    zoomGroup.append(targetGroup);

    // Create exact maxCount circles
    const dots = coords.map((pt) => {
      const c = svgEl('circle', {
        cx: pt.x.toFixed(1),
        cy: pt.y.toFixed(1),
        r: baseR.toFixed(2),
        fill: 'var(--cy)',
      });
      zoomGroup.append(c);
      return { el: c, x: pt.x, y: pt.y, dist: pt.dist };
    });

    // Bottom progress bar inside the grid frame
    const progTrack = svgEl('rect', {
      x: 24, y: GRID_H - 16, width: GRID_W - 48, height: 6, rx: 3,
      fill: 'var(--line)', 'fill-opacity': 0.5,
    });
    const progFill = svgEl('rect', {
      x: 24, y: GRID_H - 16, width: 0, height: 6, rx: 3,
      fill: 'var(--cy)',
    });
    svg.append(progTrack, progFill);

    // Right panel: big counter + label + step chips (560 x 660)
    const right = el('div');
    right.style.cssText =
      'position:absolute;left:1140px;top:84px;width:560px;height:660px;' +
      'display:flex;flex-direction:column;justify-content:center;gap:24px';
    d.append(right);

    const numCard = el('div');
    numCard.style.cssText =
      'position:relative;border:2.5px solid var(--line);border-radius:22px;padding:30px 32px;' +
      'display:flex;flex-direction:column;align-items:flex-start;gap:12px;overflow:hidden';
    const numCardBg = el('div');
    numCardBg.style.cssText = 'position:absolute;inset:0;background:var(--line);opacity:0.16;pointer-events:none';
    numCard.append(numCardBg);

    const bigNum = teachText(
      numCard,
      String(maxCount),
      'position:relative;font:800 132px/1 "DejaVu Sans Mono",monospace;font-variant-numeric:tabular-nums;color:var(--cy)'
    );
    const labelEl = teachText(
      numCard,
      p.label || '',
      'position:relative;font:700 40px/1.2 Inter,sans-serif;color:var(--mut);overflow-wrap:anywhere'
    );
    if (!p.label) labelEl.style.display = 'none';
    right.append(numCard);

    // Step trail showing exact stages
    const trail = el('div');
    trail.style.cssText = 'display:flex;flex-wrap:wrap;gap:12px;align-items:center';
    right.append(trail);

    const stagePills = stages.map((val, idx) => {
      const wrap = el('div');
      wrap.style.cssText = 'display:inline-flex;align-items:center;gap:10px';
      const pill = teachText(
        wrap,
        val.toLocaleString('en-US'),
        'padding:8px 18px;border-radius:12px;border:2px solid var(--line);' +
        'font:700 34px/1.15 "DejaVu Sans Mono",monospace;color:var(--mut)'
      );
      if (idx < stages.length - 1) {
        teachText(wrap, '→', 'font:700 34px/1 Inter,sans-serif;color:var(--mut)');
      }
      trail.append(wrap);
      return pill;
    });

    const fmt = new Intl.NumberFormat('en-US');

    return [d, u => {
      rev(titleEl, u, 0.05, 0.4, 16);

      // Determine current stage index and exact integer dot count
      let stageIdx = 0;
      let count = stages[0];

      if (u <= stageTimes[0]) {
        stageIdx = 0;
        count = stages[0];
      } else if (u >= stageTimes[stages.length - 1]) {
        stageIdx = stages.length - 1;
        count = finalCount;
      } else {
        for (let k = 0; k < stages.length - 1; k++) {
          if (u >= stageTimes[k] && u < stageTimes[k + 1]) {
            const span = Math.max(0.001, stageTimes[k + 1] - stageTimes[k]);
            const local = (u - stageTimes[k]) / span;
            // Smooth shrink during first 60% of step, hold exact stage count for last 40%
            const move = easeIO(cl(local / 0.6));
            count = Math.round(stages[k] + (stages[k + 1] - stages[k]) * move);
            stageIdx = local >= 0.55 ? k + 1 : k;
            break;
          }
        }
      }
      count = cl(count, finalCount, maxCount);
      const isFinal = count === finalCount && u >= stageTimes[stages.length - 1] - 0.05;

      // Update big counter
      bigNum.textContent = fmt.format(count);
      bigNum.style.color = isFinal ? 'var(--red)' : 'var(--cy)';
      numCard.style.borderColor = isFinal ? 'var(--red)' : 'var(--line)';

      // Smoothly zoom grid toward center dot as count shrinks
      const shrinkFrac = maxCount > finalCount
        ? cl((Math.log(maxCount) - Math.log(Math.max(1, count))) / Math.log(maxCount / Math.max(1, finalCount)))
        : 1;
      const zoom = 1 + shrinkFrac * 1.45;
      const cx = GRID_W / 2;
      const cy = GRID_H / 2;
      const tx = cx - focusX * zoom;
      const ty = cy - focusY * zoom;
      zoomGroup.setAttribute('transform', `translate(${tx.toFixed(2)} ${ty.toFixed(2)}) scale(${zoom.toFixed(4)})`);

      // Intro reveal wave before tStart, continuous subtle wave throughout
      const intro = ease(cl(u / Math.max(0.35, Math.min(0.7, tStart || 0.5))));

      for (let i = 0; i < dots.length; i++) {
        const dot = dots[i];
        if (i < count) {
          const wave = 1 + 0.11 * Math.sin(u * 4.2 - dot.dist * 9.0);
          const finalBoost = isFinal ? (1.45 + 0.18 * Math.sin(u * 5.0)) : 1;
          const r = baseR * intro * wave * finalBoost;
          dot.el.setAttribute('r', r.toFixed(2));
          dot.el.setAttribute('opacity', '1');
          dot.el.setAttribute('fill', isFinal ? 'var(--red)' : (i < finalCount ? 'var(--red)' : 'var(--cy)'));
        } else {
          dot.el.setAttribute('r', '0');
          dot.el.setAttribute('opacity', '0');
        }
      }

      // Target rings on final red dot (continuous pulse)
      const finalAlpha = isFinal ? ease(cl((u - stageTimes[stages.length - 1] + 0.15) / 0.45)) : 0;
      targetGroup.setAttribute('opacity', finalAlpha.toFixed(3));
      pulseRings.forEach((ring, k) => {
        if (finalAlpha > 0) {
          const ph = mod1(u * 0.55 + k / pulseRings.length);
          const rr = baseR * 1.8 + ph * 68;
          ring.setAttribute('r', rr.toFixed(1));
          ring.setAttribute('opacity', ((1 - ph) * 0.75 * finalAlpha).toFixed(3));
        } else {
          ring.setAttribute('r', (baseR * 2).toFixed(1));
          ring.setAttribute('opacity', '0');
        }
      });

      // Bottom progress bar
      const overallProg = cl((u - tStart) / Math.max(0.1, tFinal - tStart));
      progFill.setAttribute('width', ((GRID_W - 48) * overallProg).toFixed(1));
      progFill.setAttribute('fill', isFinal ? 'var(--red)' : 'var(--cy)');

      // Update stage pills
      stagePills.forEach((pill, idx) => {
        const reached = idx <= stageIdx || (isFinal && idx === stages.length - 1);
        const active = (isFinal && idx === stages.length - 1) || (!isFinal && idx === stageIdx);
        const isLast = idx === stages.length - 1;
        if (active) {
          pill.style.borderColor = isLast ? 'var(--red)' : 'var(--cy)';
          pill.style.color = isLast ? 'var(--red)' : 'var(--cy)';
          pill.style.opacity = '1';
        } else if (reached) {
          pill.style.borderColor = 'var(--line)';
          pill.style.color = 'var(--tx)';
          pill.style.opacity = '0.72';
        } else {
          pill.style.borderColor = 'var(--line)';
          pill.style.color = 'var(--mut)';
          pill.style.opacity = '0.35';
        }
      });
    }];
  };

  /* ──────────────────────────────────────────────────────────────────────────
   * 2) K.orbit
   * Params: { title, center, items:[{t, sub, stars, tone, at}], source }
   * ────────────────────────────────────────────────────────────────────────── */
  K.orbit = (p, S) => {
    const d = makeRoot();
    const titleEl = makeTitle(d, p.title || '');

    const items = (Array.isArray(p.items) ? p.items : []).slice(0, 8);
    const hasFooter = Boolean(p.source);

    // Diagram region: y = 72..696 (height 624) when footer exists, else 72..748 (height 676)
    const TOP_Y = 72;
    const DIAG_H = hasFooter ? 624 : 676;
    const HUB_CX = STAGE_W / 2; // 850
    const HUB_CY = DIAG_H / 2;
    const HUB_R = 118;
    const RING_R = 144;

    const COL_W = 556;
    const LEFT_X = 0;
    const RIGHT_X = STAGE_W - COL_W; // 1144

    // Inline SVG layer for hub + curved connecting lines + travelling pulses
    const svg = svgEl('svg', {
      viewBox: `0 0 ${STAGE_W} ${DIAG_H}`,
      width: STAGE_W,
      height: DIAG_H,
    });
    svg.style.cssText = `position:absolute;left:0;top:${TOP_Y}px;overflow:visible;pointer-events:none`;
    d.append(svg);

    const linesLayer = svgEl('g');
    const pulsesLayer = svgEl('g');
    const hubLayer = svgEl('g');
    svg.append(linesLayer, pulsesLayer, hubLayer);

    // Hub graphics
    const outerRing = svgEl('circle', {
      cx: HUB_CX, cy: HUB_CY, r: RING_R,
      fill: 'none', stroke: 'var(--cy)', 'stroke-width': 3,
      'stroke-dasharray': '14 12', opacity: 0.65,
    });
    const innerGlow = svgEl('circle', {
      cx: HUB_CX, cy: HUB_CY, r: HUB_R + 10,
      fill: 'var(--cy)', 'fill-opacity': 0.1,
    });
    const hubCircle = svgEl('circle', {
      cx: HUB_CX, cy: HUB_CY, r: HUB_R,
      fill: 'var(--line)', 'fill-opacity': 0.42,
      stroke: 'var(--cy)', 'stroke-width': 4,
    });
    hubLayer.append(outerRing, innerGlow, hubCircle);

    // Center hub text div (allows clean multi-line wrapping at >= 36px)
    const hubText = teachText(
      d,
      p.center || '',
      `position:absolute;left:${HUB_CX - HUB_R + 14}px;top:${TOP_Y + HUB_CY - HUB_R + 14}px;` +
      `width:${(HUB_R - 14) * 2}px;height:${(HUB_R - 14) * 2}px;` +
      'display:flex;align-items:center;justify-content:center;text-align:center;' +
      'font:800 36px/1.15 Inter,sans-serif;color:var(--tx);overflow-wrap:anywhere;padding:6px'
    );

    // Split items into left and right columns (up to 4 each, alternating for visual balance)
    const leftItems = [];
    const rightItems = [];
    items.forEach((it, idx) => {
      const entry = { it, idx, t: resolveItemTime(S, it, idx, items.length) };
      if (idx % 2 === 0 && leftItems.length < 4) {
        entry.side = 'left';
        leftItems.push(entry);
      } else if (rightItems.length < 4) {
        entry.side = 'right';
        rightItems.push(entry);
      } else {
        entry.side = 'left';
        leftItems.push(entry);
      }
    });

    const GAP_Y = 16;
    const cards = [];

    function layoutColumn(colEntries, side) {
      const m = colEntries.length;
      if (!m) return;
      const cardH = Math.min(144, Math.floor((DIAG_H - GAP_Y * (m - 1)) / m));
      const totalH = m * cardH + (m - 1) * GAP_Y;
      const startY = Math.floor((DIAG_H - totalH) / 2);

      colEntries.forEach((entry, rowIdx) => {
        const y = startY + rowIdx * (cardH + GAP_Y);
        const x = side === 'left' ? LEFT_X : RIGHT_X;
        const col = toneColor(entry.it.tone, 'var(--cy)');

        // Card container
        const card = el('div');
        card.style.cssText =
          `position:absolute;left:${x}px;top:${TOP_Y + y}px;width:${COL_W}px;height:${cardH}px;` +
          `border:2.5px solid ${col};border-radius:18px;padding:12px 22px;` +
          'display:flex;flex-direction:column;justify-content:center;gap:6px;overflow:hidden;opacity:0';

        const bg = el('div');
        bg.style.cssText = 'position:absolute;inset:0;background:var(--line);opacity:0.24;pointer-events:none';
        card.append(bg);

        const topRow = el('div');
        topRow.style.cssText = 'position:relative;display:flex;align-items:baseline;justify-content:space-between;gap:14px;min-width:0';
        card.append(topRow);

        teachText(
          topRow,
          entry.it.t || '',
          'font:750 36px/1.12 Inter,sans-serif;color:var(--tx);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0;flex:1'
        );

        if (entry.it.stars != null && String(entry.it.stars).trim() !== '') {
          teachText(
            topRow,
            String(entry.it.stars),
            'font:700 34px/1.1 "DejaVu Sans Mono",monospace;color:var(--amb);white-space:nowrap;flex:none'
          );
        }

        if (entry.it.sub) {
          teachText(
            card,
            entry.it.sub,
            'position:relative;font:500 34px/1.12 Inter,sans-serif;color:var(--mut);white-space:nowrap;overflow:hidden;text-overflow:ellipsis'
          );
        }

        d.append(card);

        // Bezier path from hub edge to card inner edge
        const anchorY = y + cardH / 2;
        const anchorX = side === 'left' ? (LEFT_X + COL_W) : RIGHT_X;
        const angle = Math.atan2(anchorY - HUB_CY, anchorX - HUB_CX);
        const startPt = [HUB_CX + Math.cos(angle) * HUB_R, HUB_CY + Math.sin(angle) * HUB_R];
        const endPt = [anchorX, anchorY];
        const midX = (startPt[0] + endPt[0]) / 2;
        const cp1 = [midX, startPt[1]];
        const cp2 = [midX, endPt[1]];

        const pathD = `M ${startPt[0].toFixed(1)} ${startPt[1].toFixed(1)} ` +
          `C ${cp1[0].toFixed(1)} ${cp1[1].toFixed(1)}, ${cp2[0].toFixed(1)} ${cp2[1].toFixed(1)}, ` +
          `${endPt[0].toFixed(1)} ${endPt[1].toFixed(1)}`;

        const wire = svgEl('path', {
          d: pathD,
          fill: 'none',
          stroke: col,
          'stroke-width': 3.5,
          'stroke-linecap': 'round',
          pathLength: 1,
          'stroke-dasharray': 1,
          'stroke-dashoffset': 1,
          opacity: 0.78,
        });
        linesLayer.append(wire);

        // Small node dot at card connection point
        const pin = svgEl('circle', {
          cx: endPt[0].toFixed(1),
          cy: endPt[1].toFixed(1),
          r: 6,
          fill: col,
          opacity: 0,
        });
        linesLayer.append(pin);

        // Two continuous travelling pulses per line
        const pulses = [0, 1].map(() => {
          const dot = svgEl('circle', {
            cx: startPt[0].toFixed(1),
            cy: startPt[1].toFixed(1),
            r: 7,
            fill: col,
            opacity: 0,
          });
          pulsesLayer.append(dot);
          return dot;
        });

        cards.push({
          card,
          wire,
          pin,
          pulses,
          side,
          idx: entry.idx,
          t: entry.t,
          pts: [startPt, cp1, cp2, endPt],
        });
      });
    }

    layoutColumn(leftItems, 'left');
    layoutColumn(rightItems, 'right');

    // Footer (p.source) at >= 34px, strictly inside y <= 758
    const footerEl = hasFooter
      ? teachText(
          d,
          p.source,
          'position:absolute;left:0;top:710px;width:1700px;height:46px;display:flex;align-items:center;justify-content:flex-end;' +
          'font:500 34px/1.15 Inter,sans-serif;color:var(--mut);white-space:nowrap;overflow:hidden;text-overflow:ellipsis'
        )
      : null;

    return [d, u => {
      rev(titleEl, u, 0.05, 0.4, 16);

      // Hub intro + continuous orbital rotation and glow breath
      const hubK = ease(cl(u / 0.5));
      hubLayer.setAttribute('opacity', hubK.toFixed(3));
      hubText.style.opacity = String(hubK);
      outerRing.setAttribute('transform', `rotate(${(u * 16).toFixed(2)} ${HUB_CX} ${HUB_CY})`);
      innerGlow.setAttribute('fill-opacity', (0.08 + 0.07 * (0.5 + 0.5 * Math.sin(u * 2.8))).toFixed(3));

      // Cards fly in, lines draw, pulses travel continuously
      cards.forEach(c => {
        const fly = ease(cl((u - c.t) / 0.55));
        const offset = (c.side === 'left' ? -110 : 110) * (1 - fly);
        c.card.style.opacity = String(fly);
        c.card.style.transform = `translateX(${offset.toFixed(1)}px)`;

        const draw = easeIO(cl((u - (c.t + 0.08)) / 0.55));
        c.wire.setAttribute('stroke-dashoffset', (1 - draw).toFixed(4));
        c.wire.setAttribute('opacity', draw > 0 ? (0.78 * draw).toFixed(3) : '0');
        c.pin.setAttribute('opacity', cl((draw - 0.85) / 0.15).toFixed(3));

        const pulseGate = ease(cl((u - (c.t + 0.45)) / 0.35));
        c.pulses.forEach((dot, k) => {
          if (pulseGate <= 0.01) {
            dot.setAttribute('cx', c.pts[0][0].toFixed(1));
            dot.setAttribute('cy', c.pts[0][1].toFixed(1));
            dot.setAttribute('opacity', '0');
            return;
          }
          const ph = mod1(u * 0.44 + c.idx * 0.19 + k * 0.5);
          const [px, py] = cubicPoint(c.pts[0], c.pts[1], c.pts[2], c.pts[3], ph);
          const edgeFade = Math.min(cl(ph / 0.12), cl((1 - ph) / 0.12));
          dot.setAttribute('cx', px.toFixed(1));
          dot.setAttribute('cy', py.toFixed(1));
          dot.setAttribute('opacity', (pulseGate * edgeFade).toFixed(3));
        });
      });

      if (footerEl) {
        rev(footerEl, u, 0.35, 0.45, 10);
      }
    }];
  };

  /* ──────────────────────────────────────────────────────────────────────────
   * 3) K.ownership
   * Params: { title, mode:"compile"|"gc", steps:[{t, at}] }
   * ────────────────────────────────────────────────────────────────────────── */
  K.ownership = (p, S) => {
    const d = makeRoot();
    const titleEl = makeTitle(d, p.title || '');
    const mode = p.mode === 'gc' ? 'gc' : 'compile';
    const steps = Array.isArray(p.steps) && p.steps.length ? p.steps : [{ t: '' }];
    const stepTimes = steps.map((st, i) => resolveItemTime(S, st, i, steps.length));

    // Diagram SVG: y = 76..608 (1700 x 532)
    const DIAG_Y = 76;
    const DIAG_H = 532;
    const svg = svgEl('svg', {
      viewBox: `0 0 ${STAGE_W} ${DIAG_H}`,
      width: STAGE_W,
      height: DIAG_H,
    });
    svg.style.cssText = `position:absolute;left:0;top:${DIAG_Y}px;overflow:visible`;
    d.append(svg);

    // Caption bar: y = 622..750 (1700 x 128)
    const capWrap = el('div');
    capWrap.style.cssText =
      'position:absolute;left:0;top:622px;width:1700px;height:128px;' +
      'border:2.5px solid var(--line);border-radius:20px;padding:18px 32px;' +
      'display:flex;align-items:center;gap:24px;overflow:hidden';
    const capBg = el('div');
    capBg.style.cssText = 'position:absolute;inset:0;background:var(--line);opacity:0.18;pointer-events:none';
    capWrap.append(capBg);

    const stepBadge = teachText(
      capWrap,
      `1 / ${steps.length}`,
      'position:relative;flex:none;padding:10px 20px;border-radius:12px;border:2px solid var(--cy);' +
      'font:700 34px/1 "DejaVu Sans Mono",monospace;color:var(--cy);white-space:nowrap'
    );
    const capText = teachText(
      capWrap,
      '',
      'position:relative;flex:1;min-width:0;font:700 38px/1.2 Inter,sans-serif;color:var(--tx);' +
      'overflow:hidden;text-overflow:ellipsis;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical'
    );
    d.append(capWrap);

    function activeStep(u) {
      let act = 0;
      for (let i = 0; i < stepTimes.length; i++) {
        if (u >= stepTimes[i]) act = i;
      }
      return act;
    }

    if (mode === 'compile') {
      // ── COMPILE MODE: value box handed from owner to owner; later use by old owner stopped by red cross ──
      const O1_X = 90, O1_Y = 92, OW = 440, OH = 330;
      const O2_X = 1170, O2_Y = 92;
      const SLOT1_CX = O1_X + OW / 2; // 310
      const SLOT2_CX = O2_X + OW / 2; // 1390
      const SLOT_CY = O1_Y + 205;     // 297

      // Owner 1 container
      const o1Rect = svgEl('rect', {
        x: O1_X, y: O1_Y, width: OW, height: OH, rx: 22,
        fill: 'var(--line)', 'fill-opacity': 0.2,
        stroke: 'var(--cy)', 'stroke-width': 4,
      });
      const o1Label = svgEl('text', {
        x: SLOT1_CX, y: O1_Y + 56, 'text-anchor': 'middle',
        fill: 'var(--tx)', 'font-size': 38, 'font-weight': 800,
      }, 'Owner A');
      const o1Slot = svgEl('rect', {
        x: SLOT1_CX - 140, y: SLOT_CY - 68, width: 280, height: 136, rx: 16,
        fill: 'none', stroke: 'var(--mut)', 'stroke-width': 3, 'stroke-dasharray': '10 10', opacity: 0.45,
      });
      const o1EmptyTxt = svgEl('text', {
        x: SLOT1_CX, y: SLOT_CY + 12, 'text-anchor': 'middle',
        fill: 'var(--mut)', 'font-size': 34, 'font-weight': 700, opacity: 0,
      }, 'moved');

      // Owner 2 container
      const o2Rect = svgEl('rect', {
        x: O2_X, y: O2_Y, width: OW, height: OH, rx: 22,
        fill: 'var(--line)', 'fill-opacity': 0.2,
        stroke: 'var(--line)', 'stroke-width': 4,
      });
      const o2Label = svgEl('text', {
        x: SLOT2_CX, y: O2_Y + 56, 'text-anchor': 'middle',
        fill: 'var(--tx)', 'font-size': 38, 'font-weight': 800,
      }, 'Owner B');
      const o2Slot = svgEl('rect', {
        x: SLOT2_CX - 140, y: SLOT_CY - 68, width: 280, height: 136, rx: 16,
        fill: 'none', stroke: 'var(--line)', 'stroke-width': 3, 'stroke-dasharray': '10 10', opacity: 0.5,
      });

      // Handoff curved arrow between Owner A and Owner B
      const arrowP0 = [O1_X + OW + 16, SLOT_CY - 30];
      const arrowP1 = [STAGE_W / 2 - 140, 120];
      const arrowP2 = [STAGE_W / 2 + 140, 120];
      const arrowP3 = [O2_X - 16, SLOT_CY - 30];
      const arrowD = `M ${arrowP0[0]} ${arrowP0[1]} C ${arrowP1[0]} ${arrowP1[1]}, ${arrowP2[0]} ${arrowP2[1]}, ${arrowP3[0]} ${arrowP3[1]}`;

      const moveArrow = svgEl('path', {
        d: arrowD, fill: 'none', stroke: 'var(--cy)', 'stroke-width': 6,
        'stroke-linecap': 'round', pathLength: 1, 'stroke-dasharray': 1, 'stroke-dashoffset': 1,
      });
      const moveHead = svgEl('path', {
        d: `M ${arrowP3[0] - 28} ${arrowP3[1] - 24} L ${arrowP3[0]} ${arrowP3[1]} L ${arrowP3[0] - 32} ${arrowP3[1] + 10}`,
        fill: 'none', stroke: 'var(--cy)', 'stroke-width': 6, 'stroke-linecap': 'round', 'stroke-linejoin': 'round', opacity: 0,
      });
      const movePulse = svgEl('circle', { cx: arrowP0[0], cy: arrowP0[1], r: 9, fill: 'var(--cy)', opacity: 0 });
      const moveTag = svgEl('text', {
        x: STAGE_W / 2, y: 120, 'text-anchor': 'middle',
        fill: 'var(--cy)', 'font-size': 36, 'font-weight': 800, opacity: 0,
      }, 'move');

      // Moving Value Box
      const valGroup = svgEl('g');
      const valAura = svgEl('rect', {
        x: -142, y: -68, width: 284, height: 136, rx: 18,
        fill: 'var(--cy)', 'fill-opacity': 0.16,
      });
      const valBox = svgEl('rect', {
        x: -134, y: -60, width: 268, height: 120, rx: 16,
        fill: 'var(--line)', 'fill-opacity': 0.55,
        stroke: 'var(--cy)', 'stroke-width': 4.5,
      });
      const valText = svgEl('text', {
        x: 0, y: 14, 'text-anchor': 'middle',
        fill: 'var(--tx)', 'font-size': 40, 'font-weight': 800,
      }, 'Value');
      valGroup.append(valAura, valBox, valText);

      // Attempted reuse by old owner + Red Cross stop
      const reuseGroup = svgEl('g', { opacity: 0 });
      const reuseLine = svgEl('path', {
        d: `M ${SLOT1_CX} ${O1_Y + OH + 72} L ${SLOT1_CX} ${SLOT_CY + 68}`,
        fill: 'none', stroke: 'var(--red)', 'stroke-width': 5, 'stroke-dasharray': '12 10',
        pathLength: 1,
      });
      const reusePulse = svgEl('circle', { cx: SLOT1_CX, cy: O1_Y + OH + 72, r: 9, fill: 'var(--red)', opacity: 0 });
      const crossBg = svgEl('circle', {
        cx: SLOT1_CX, cy: SLOT_CY, r: 58,
        fill: 'var(--red)', 'fill-opacity': 0.18,
        stroke: 'var(--red)', 'stroke-width': 4, opacity: 0,
      });
      const cross1 = svgEl('path', {
        d: `M ${SLOT1_CX - 34} ${SLOT_CY - 34} L ${SLOT1_CX + 34} ${SLOT_CY + 34}`,
        fill: 'none', stroke: 'var(--red)', 'stroke-width': 10, 'stroke-linecap': 'round',
        pathLength: 1, 'stroke-dasharray': 1, 'stroke-dashoffset': 1,
      });
      const cross2 = svgEl('path', {
        d: `M ${SLOT1_CX + 34} ${SLOT_CY - 34} L ${SLOT1_CX - 34} ${SLOT_CY + 34}`,
        fill: 'none', stroke: 'var(--red)', 'stroke-width': 10, 'stroke-linecap': 'round',
        pathLength: 1, 'stroke-dasharray': 1, 'stroke-dashoffset': 1,
      });
      const stopLabel = svgEl('text', {
        x: SLOT1_CX, y: O1_Y + OH + 106, 'text-anchor': 'middle',
        fill: 'var(--red)', 'font-size': 36, 'font-weight': 800, opacity: 0,
      }, 'blocked at compile');
      reuseGroup.append(reuseLine, reusePulse, crossBg, cross1, cross2, stopLabel);

      svg.append(
        o1Rect, o1Label, o1Slot, o1EmptyTxt,
        o2Rect, o2Label, o2Slot,
        moveArrow, moveHead, movePulse, moveTag,
        valGroup,
        reuseGroup
      );

      // Determine key phase times from stepTimes
      const dur = sceneDuration(S);
      const tMove = steps.length >= 2 ? stepTimes[1] : dur * 0.35;
      const tBlock = steps.length >= 3 ? stepTimes[2] : (tMove + Math.max(1.2, (dur - tMove) * 0.48));

      return [d, u => {
        rev(titleEl, u, 0.05, 0.4, 16);
        rev(capWrap, u, 0.1, 0.4, 12);

        const act = activeStep(u);
        stepBadge.textContent = `${act + 1} / ${steps.length}`;
        capText.textContent = String((steps[act] && steps[act].t) || '');

        const moveP = easeIO(cl((u - tMove) / 0.95));
        const blockP = ease(cl((u - tBlock) / 0.6));

        // Badge + caption border reflect blocked state
        const blocked = u >= tBlock;
        stepBadge.style.borderColor = blocked ? 'var(--red)' : 'var(--cy)';
        stepBadge.style.color = blocked ? 'var(--red)' : 'var(--cy)';

        // Handoff arrow drawing + continuous pulse
        const arrowDraw = easeIO(cl((u - (tMove - 0.1)) / 0.65));
        moveArrow.setAttribute('stroke-dashoffset', (1 - arrowDraw).toFixed(4));
        moveHead.setAttribute('opacity', cl((arrowDraw - 0.78) / 0.22).toFixed(3));
        moveTag.setAttribute('opacity', ease(cl((u - tMove) / 0.4)).toFixed(3));

        if (arrowDraw > 0.85) {
          const ph = mod1(u * 0.55);
          const [px, py] = cubicPoint(arrowP0, arrowP1, arrowP2, arrowP3, ph);
          const ef = Math.min(cl(ph / 0.15), cl((1 - ph) / 0.15));
          movePulse.setAttribute('cx', px.toFixed(1));
          movePulse.setAttribute('cy', py.toFixed(1));
          movePulse.setAttribute('opacity', (ef * 0.9).toFixed(3));
        } else {
          movePulse.setAttribute('cx', arrowP0[0].toFixed(1));
          movePulse.setAttribute('cy', arrowP0[1].toFixed(1));
          movePulse.setAttribute('opacity', '0');
        }

        // Value box smoothly glides along an arc from Owner A to Owner B
        const vx = SLOT1_CX + (SLOT2_CX - SLOT1_CX) * moveP;
        const vy = SLOT_CY - Math.sin(moveP * Math.PI) * 105;
        const pulseScale = 1 + 0.028 * Math.sin(u * 4.0);
        valGroup.setAttribute('transform', `translate(${vx.toFixed(1)} ${vy.toFixed(1)}) scale(${pulseScale.toFixed(4)})`);
        const valTone = moveP > 0.8 ? 'var(--grn)' : 'var(--cy)';
        valBox.setAttribute('stroke', valTone);
        valAura.setAttribute('fill', valTone);
        valAura.setAttribute('fill-opacity', (0.12 + 0.08 * (0.5 + 0.5 * Math.sin(u * 3.5))).toFixed(3));

        // Owner borders
        o1Rect.setAttribute('stroke', blocked ? 'var(--red)' : (moveP > 0.5 ? 'var(--line)' : 'var(--cy)'));
        o2Rect.setAttribute('stroke', moveP > 0.75 ? 'var(--grn)' : 'var(--line)');
        o1EmptyTxt.setAttribute('opacity', blocked ? '0' : cl((moveP - 0.35) / 0.4).toFixed(3));

        // Blocked reuse & red cross
        reuseGroup.setAttribute('opacity', blockP > 0 ? '1' : '0');
        crossBg.setAttribute('opacity', blockP.toFixed(3));
        cross1.setAttribute('stroke-dashoffset', (1 - cl(blockP * 1.6)).toFixed(4));
        cross2.setAttribute('stroke-dashoffset', (1 - cl((blockP - 0.3) * 1.6)).toFixed(4));
        stopLabel.setAttribute('opacity', cl((blockP - 0.25) / 0.6).toFixed(3));

        if (blockP > 0.2) {
          // Continuous pulse attempting to reach Owner A and stopping at the red cross
          const ph = mod1(u * 0.75);
          const py = (O1_Y + OH + 72) - ph * ((O1_Y + OH + 72) - (SLOT_CY + 62));
          reusePulse.setAttribute('cy', py.toFixed(1));
          reusePulse.setAttribute('opacity', (blockP * (1 - ph * 0.6)).toFixed(3));
        } else {
          reusePulse.setAttribute('cy', (O1_Y + OH + 72).toFixed(1));
          reusePulse.setAttribute('opacity', '0');
        }
      }];
    }

    // ── GC MODE: objects appear, sweeper bar moves across and removes unreferenced ones ──
    const HEAP_X = 370, HEAP_Y = 36, HEAP_W = 1280, HEAP_H = 456;

    // Roots box on the left
    const rootsBox = svgEl('rect', {
      x: 36, y: 76, width: 264, height: 376, rx: 22,
      fill: 'var(--line)', 'fill-opacity': 0.2,
      stroke: 'var(--cy)', 'stroke-width': 4,
    });
    const rootsTitle = svgEl('text', {
      x: 168, y: 132, 'text-anchor': 'middle',
      fill: 'var(--cy)', 'font-size': 38, 'font-weight': 800,
    }, 'Roots');
    const rootPorts = [
      { id: 'r1', x: 264, y: 215, label: 'ref 1' },
      { id: 'r2', x: 264, y: 365, label: 'ref 2' },
    ];
    svg.append(rootsBox, rootsTitle);
    rootPorts.forEach(rp => {
      svg.append(svgEl('text', {
        x: 152, y: rp.y + 12, 'text-anchor': 'middle',
        fill: 'var(--tx)', 'font-size': 34, 'font-weight': 700,
      }, rp.label));
      svg.append(svgEl('circle', {
        cx: rp.x, cy: rp.y, r: 10, fill: 'var(--cy)',
      }));
    });

    // Heap container
    svg.append(svgEl('rect', {
      x: HEAP_X, y: HEAP_Y, width: HEAP_W, height: HEAP_H, rx: 22,
      fill: 'var(--line)', 'fill-opacity': 0.14,
      stroke: 'var(--line)', 'stroke-width': 2.5,
    }));
    svg.append(svgEl('text', {
      x: HEAP_X + 28, y: HEAP_Y + 46,
      fill: 'var(--mut)', 'font-size': 34, 'font-weight': 700,
    }, 'Heap'));

    // Deterministic heap objects (3 referenced, 3 unreferenced)
    const objs = [
      { id: 'A', x: 560,  y: 195, live: true },
      { id: 'B', x: 640,  y: 385, live: true },
      { id: 'D', x: 890,  y: 375, live: false },
      { id: 'C', x: 1020, y: 185, live: true },
      { id: 'E', x: 1290, y: 345, live: false },
      { id: 'F', x: 1510, y: 205, live: false },
    ];
    const objById = new Map(objs.map(o => [o.id, o]));
    const NODE_R = 54;

    const edgesLayer = svgEl('g');
    const nodesLayer = svgEl('g');
    const sweepLayer = svgEl('g');
    svg.append(edgesLayer, nodesLayer, sweepLayer);

    // Reference links
    const edgeSpecs = [
      { from: rootPorts[0], to: objById.get('A'), live: true },
      { from: objById.get('A'), to: objById.get('C'), live: true },
      { from: rootPorts[1], to: objById.get('B'), live: true },
      { from: objById.get('E'), to: objById.get('F'), live: false },
    ];

    const edgeEls = edgeSpecs.map(spec => {
      const line = svgEl('line', {
        x1: spec.from.x, y1: spec.from.y, x2: spec.to.x, y2: spec.to.y,
        stroke: spec.live ? 'var(--cy)' : 'var(--mut)',
        'stroke-width': 4,
        'stroke-dasharray': spec.live ? '' : '10 10',
        opacity: 0,
      });
      const pulse = svgEl('circle', {
        cx: spec.from.x, cy: spec.from.y, r: 7,
        fill: spec.live ? 'var(--grn)' : 'var(--mut)',
        opacity: 0,
      });
      edgesLayer.append(line, pulse);
      return { spec, line, pulse };
    });

    // Heap object nodes + freed ghost rings
    const objEls = objs.map((o, idx) => {
      const ghost = svgEl('circle', {
        cx: o.x, cy: o.y, r: NODE_R - 6,
        fill: 'none', stroke: 'var(--line)', 'stroke-width': 2.5, 'stroke-dasharray': '8 8', opacity: 0,
      });
      nodesLayer.append(ghost);

      const g = svgEl('g', { transform: `translate(${o.x} ${o.y}) scale(0)` });
      const ring = svgEl('circle', {
        cx: 0, cy: 0, r: NODE_R,
        fill: 'var(--line)', 'fill-opacity': 0.55,
        stroke: 'var(--cy)', 'stroke-width': 4.5,
      });
      const lbl = svgEl('text', {
        x: 0, y: 13, 'text-anchor': 'middle',
        fill: 'var(--tx)', 'font-size': 40, 'font-weight': 800,
      }, o.id);
      g.append(ring, lbl);
      nodesLayer.append(g);
      return { o, idx, g, ring, lbl, ghost };
    });

    // Sweeper bar
    const sweepGlow = svgEl('rect', {
      x: HEAP_X - 36, y: HEAP_Y + 4, width: 36, height: HEAP_H - 8,
      fill: 'var(--amb)', 'fill-opacity': 0.22,
    });
    const sweepLine = svgEl('line', {
      x1: HEAP_X, y1: HEAP_Y, x2: HEAP_X, y2: HEAP_Y + HEAP_H,
      stroke: 'var(--amb)', 'stroke-width': 6, 'stroke-linecap': 'round',
    });
    const sweepBadge = svgEl('text', {
      x: HEAP_X, y: HEAP_Y - 8, 'text-anchor': 'middle',
      fill: 'var(--amb)', 'font-size': 34, 'font-weight': 800,
    }, 'sweep');
    sweepLayer.append(sweepGlow, sweepLine, sweepBadge);
    sweepLayer.setAttribute('opacity', '0');

    const dur = sceneDuration(S);
    const tMark = steps.length >= 3 ? stepTimes[1] : (stepTimes[0] + Math.max(0.8, (dur - stepTimes[0]) * 0.28));
    const tSweep = steps.length >= 3
      ? stepTimes[2]
      : (steps.length >= 2 ? stepTimes[1] : dur * 0.45);
    const sweepDur = Math.max(1.4, Math.min(3.2, dur - tSweep - 0.3));

    return [d, u => {
      rev(titleEl, u, 0.05, 0.4, 16);
      rev(capWrap, u, 0.1, 0.4, 12);

      const act = activeStep(u);
      stepBadge.textContent = `${act + 1} / ${steps.length}`;
      capText.textContent = String((steps[act] && steps[act].t) || '');

      const markP = ease(cl((u - tMark) / 0.5));
      const sweepRaw = cl((u - tSweep) / sweepDur);
      const sweepEase = easeIO(sweepRaw);
      const sweepX = HEAP_X + 20 + sweepEase * (HEAP_W - 40);
      const sweeping = u >= tSweep;

      stepBadge.style.borderColor = sweeping ? 'var(--amb)' : 'var(--cy)';
      stepBadge.style.color = sweeping ? 'var(--amb)' : 'var(--cy)';

      // Sweeper bar position and visibility
      const sweepVis = sweeping ? (sweepRaw < 0.96 ? ease(cl((u - tSweep) / 0.25)) : cl((1 - sweepRaw) / 0.04)) : 0;
      sweepLayer.setAttribute('opacity', sweepVis.toFixed(3));
      sweepLine.setAttribute('x1', sweepX.toFixed(1));
      sweepLine.setAttribute('x2', sweepX.toFixed(1));
      sweepGlow.setAttribute('x', (sweepX - 36).toFixed(1));
      sweepBadge.setAttribute('x', cl(sweepX, HEAP_X + 70, HEAP_X + HEAP_W - 70).toFixed(1));

      // Update heap objects
      objEls.forEach(({ o, idx, g, ring, ghost }) => {
        const appear = ease(cl((u - (0.15 + idx * 0.14)) / 0.45));
        const swept = sweeping && sweepX >= o.x;
        const removeP = !o.live && swept ? ease(cl((sweepX - o.x) / 90)) : 0;

        const pulse = o.live ? (1 + 0.045 * Math.sin(u * 3.8 + idx)) : 1;
        const sc = appear * (1 - 0.65 * removeP) * pulse;
        const op = appear * (1 - removeP);

        g.setAttribute('transform', `translate(${o.x} ${o.y}) scale(${sc.toFixed(4)})`);
        g.setAttribute('opacity', op.toFixed(3));

        if (o.live) {
          const hitBoost = sweeping && Math.abs(sweepX - o.x) < 70;
          ring.setAttribute('stroke', markP > 0.3 || hitBoost ? 'var(--grn)' : 'var(--cy)');
          ring.setAttribute('stroke-width', hitBoost ? '6.5' : '4.5');
        } else {
          ring.setAttribute('stroke', removeP > 0.05 ? 'var(--red)' : (markP > 0.3 ? 'var(--amb)' : 'var(--mut)'));
          ring.setAttribute('stroke-dasharray', markP > 0.3 ? '8 8' : '');
        }
        ghost.setAttribute('opacity', (!o.live ? removeP * 0.55 : 0).toFixed(3));
      });

      // Update reference edges and continuous travelling pulses on live references
      edgeEls.forEach(({ spec, line, pulse }, idx) => {
        const appear = ease(cl((u - (0.35 + idx * 0.12)) / 0.4));
        const deadRemove = !spec.live && sweeping
          ? ease(cl((sweepX - Math.min(spec.from.x, spec.to.x)) / 90))
          : 0;
        const op = appear * (1 - deadRemove);
        line.setAttribute('opacity', (op * (spec.live ? 0.85 : 0.55)).toFixed(3));
        line.setAttribute('stroke', spec.live ? (markP > 0.3 ? 'var(--grn)' : 'var(--cy)') : 'var(--mut)');

        if (spec.live && appear > 0.5) {
          const ph = mod1(u * 0.52 + idx * 0.27);
          const px = spec.from.x + (spec.to.x - spec.from.x) * ph;
          const py = spec.from.y + (spec.to.y - spec.from.y) * ph;
          const ef = Math.min(cl(ph / 0.15), cl((1 - ph) / 0.15));
          pulse.setAttribute('cx', px.toFixed(1));
          pulse.setAttribute('cy', py.toFixed(1));
          pulse.setAttribute('opacity', (appear * ef * 0.95).toFixed(3));
        } else {
          pulse.setAttribute('cx', String(spec.from.x));
          pulse.setAttribute('cy', String(spec.from.y));
          pulse.setAttribute('opacity', '0');
        }
      });
    }];
  };
})();
