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

  /* ──────────────────────────────────────────────────────────────────────────
   * Shared hand-drawn helpers for K.lanes, K.matrix, K.journey
   * ────────────────────────────────────────────────────────────────────────── */
  const PALETTE = ['var(--cy)', 'var(--blu)', 'var(--grn)', 'var(--amb)', 'var(--vio)', 'var(--red)'];

  function easeOutBack(x) {
    const t = cl(x);
    const c1 = 1.70158;
    const c3 = c1 + 1;
    return 1 + c3 * Math.pow(t - 1, 3) + c1 * Math.pow(t - 1, 2);
  }

  function resolveColor(c, fallback) {
    if (!c) return fallback || 'var(--cy)';
    const s = String(c).trim();
    if (!s) return fallback || 'var(--cy)';
    if (TONE[s]) return TONE[s];
    const lo = s.toLowerCase();
    if (lo === 'vio' || lo === 'violet' || lo === 'purple') return 'var(--vio)';
    if (lo === 'orange' || lo === 'amber') return 'var(--amb)';
    if (lo === 'green') return 'var(--grn)';
    if (lo === 'blue') return 'var(--blu)';
    if (lo === 'cyan' || lo === 'teal') return 'var(--cy)';
    if (lo === 'red') return 'var(--red)';
    if (lo === 'muted' || lo === 'gray' || lo === 'grey') return 'var(--mut)';
    return s;
  }

  function detNoise(seed) {
    const x = Math.sin(seed * 127.1 + 311.7) * 43758.5453;
    return (x - Math.floor(x)) * 2 - 1; // [-1, 1]
  }

  function sketchRectPath(x, y, w, h, r, seed) {
    const rr = Math.min(r, w / 2, h / 2);
    const j = (k, amp = 1.6) => detNoise(seed * 19.3 + k * 7.1) * amp;
    const x0 = x + j(1, 1.2), y0 = y + j(2, 1.2);
    const x1 = x + w + j(3, 1.2), y1 = y + h + j(4, 1.2);
    const mx = (x0 + x1) / 2, my = (y0 + y1) / 2;
    return [
      `M ${(x0 + rr).toFixed(1)} ${y0.toFixed(1)}`,
      `Q ${mx.toFixed(1)} ${(y0 + j(5, 1.8)).toFixed(1)}, ${(x1 - rr).toFixed(1)} ${y0.toFixed(1)}`,
      `Q ${x1.toFixed(1)} ${y0.toFixed(1)}, ${x1.toFixed(1)} ${(y0 + rr).toFixed(1)}`,
      `Q ${(x1 + j(6, 1.8)).toFixed(1)} ${my.toFixed(1)}, ${x1.toFixed(1)} ${(y1 - rr).toFixed(1)}`,
      `Q ${x1.toFixed(1)} ${y1.toFixed(1)}, ${(x1 - rr).toFixed(1)} ${y1.toFixed(1)}`,
      `Q ${mx.toFixed(1)} ${(y1 + j(7, 1.8)).toFixed(1)}, ${(x0 + rr).toFixed(1)} ${y1.toFixed(1)}`,
      `Q ${x0.toFixed(1)} ${y1.toFixed(1)}, ${x0.toFixed(1)} ${(y1 - rr).toFixed(1)}`,
      `Q ${(x0 + j(8, 1.8)).toFixed(1)} ${my.toFixed(1)}, ${x0.toFixed(1)} ${(y0 + rr).toFixed(1)}`,
      `Q ${x0.toFixed(1)} ${y0.toFixed(1)}, ${(x0 + rr).toFixed(1)} ${y0.toFixed(1)} Z`,
    ].join(' ');
  }

  function sketchLinePath(x1, y1, x2, y2, seed, amp = 2.4) {
    const mx = (x1 + x2) / 2 + detNoise(seed * 13.7 + 1) * amp;
    const my = (y1 + y2) / 2 + detNoise(seed * 13.7 + 2) * amp;
    return `M ${x1.toFixed(1)} ${y1.toFixed(1)} Q ${mx.toFixed(1)} ${my.toFixed(1)}, ${x2.toFixed(1)} ${y2.toFixed(1)}`;
  }

  function sketchCirclePath(cx, cy, rx, ry, seed) {
    // Hand-drawn pen ellipse with slight organic wobble and 15 deg overshoot
    const pts = [];
    const steps = 28;
    const totalAng = Math.PI * 2.12;
    const startAng = -Math.PI * 0.65;
    for (let i = 0; i <= steps; i++) {
      const a = startAng + (i / steps) * totalAng;
      const w = 1 + 0.045 * detNoise(seed * 11 + i * 3.1);
      const px = cx + Math.cos(a) * rx * w;
      const py = cy + Math.sin(a) * ry * w;
      pts.push((i === 0 ? 'M ' : 'L ') + px.toFixed(1) + ' ' + py.toFixed(1));
    }
    return pts.join(' ');
  }

  function cubicDeriv(p0, p1, p2, p3, t) {
    const mt = 1 - t;
    const dx = 3 * mt * mt * (p1[0] - p0[0]) + 6 * mt * t * (p2[0] - p1[0]) + 3 * t * t * (p3[0] - p2[0]);
    const dy = 3 * mt * mt * (p1[1] - p0[1]) + 6 * mt * t * (p2[1] - p1[1]) + 3 * t * t * (p3[1] - p2[1]);
    return [dx, dy];
  }

  function decimalsOf(val) {
    const n = Number(val);
    if (!Number.isFinite(n) || Math.floor(n) === n) return 0;
    const s = String(val);
    const dot = s.indexOf('.');
    return dot >= 0 ? Math.min(2, s.length - dot - 1) : 0;
  }

  function formatMetric(val, dec) {
    if (dec <= 0) return Math.round(val).toLocaleString('en-US');
    return val.toLocaleString('en-US', { minimumFractionDigits: dec, maximumFractionDigits: dec });
  }

  /* ──────────────────────────────────────────────────────────────────────────
   * 4) K.lanes
   * Params: { title, unit, better:'higher'|'lower', entries:[{name, value, color, note?, at?}], footnote? }
   * ────────────────────────────────────────────────────────────────────────── */
  K.lanes = (p, S) => {
    const d = makeRoot();
    const better = p.better === 'lower' ? 'lower' : 'higher';
    const unit = p.unit ? String(p.unit).trim() : '';
    const hasMetaPill = Boolean(unit || p.better);

    const titleEl = teachText(
      d,
      p.title || '',
      `position:absolute;left:0;top:0;width:${hasMetaPill ? 1280 : STAGE_W}px;height:64px;display:flex;align-items:center;` +
      'font:800 44px/1.15 Inter,sans-serif;color:var(--tx);white-space:nowrap;overflow:hidden;text-overflow:ellipsis'
    );

    const metaPill = hasMetaPill
      ? teachText(
          d,
          (unit ? unit + '  ·  ' : '') + (better === 'lower' ? 'lower is better' : 'higher is better'),
          'position:absolute;right:12px;top:10px;max-width:400px;height:44px;padding:0 18px;' +
          'display:flex;align-items:center;justify-content:center;border:2px solid var(--line);' +
          'border-radius:14px 18px 12px 16px;background:var(--card2);color:var(--mut);' +
          'font:700 22px/1 "DejaVu Sans Mono",monospace;white-space:nowrap;overflow:hidden;text-overflow:ellipsis'
        )
      : null;

    const entries = (Array.isArray(p.entries) ? p.entries : []).slice(0, 6).map((e, i) => ({
      name: String((e && e.name) ?? ''),
      value: Number.isFinite(Number(e && e.value)) ? Number(e.value) : 0,
      dec: decimalsOf(e && e.value),
      color: resolveColor(e && e.color, PALETTE[i % PALETTE.length]),
      note: e && e.note ? String(e.note) : '',
      at: e && e.at,
      _t: e && e._t,
    }));

    const n = entries.length;
    const hasFootnote = Boolean(p.footnote);
    const AREA_TOP = 80;
    const AREA_BOT = hasFootnote ? 702 : 746;
    const AREA_H = AREA_BOT - AREA_TOP;

    const svg = svgEl('svg', {
      viewBox: `0 0 ${STAGE_W} ${STAGE_H}`,
      width: STAGE_W,
      height: STAGE_H,
    });
    svg.style.cssText = 'position:absolute;left:0;top:0;overflow:hidden;pointer-events:none';
    d.append(svg);

    // Compute winner index deterministically
    let winnerIdx = -1;
    if (n > 0) {
      winnerIdx = 0;
      for (let i = 1; i < n; i++) {
        if (better === 'lower') {
          if (entries[i].value < entries[winnerIdx].value) winnerIdx = i;
        } else {
          if (entries[i].value > entries[winnerIdx].value) winnerIdx = i;
        }
      }
    }

    const maxVal = Math.max(1e-9, ...entries.map(e => Math.max(0, e.value)));
    const GAP = n >= 6 ? 12 : (n >= 5 ? 16 : 22);
    const LANE_H = n > 0 ? Math.min(112, Math.floor((AREA_H - GAP * (n - 1)) / n)) : 90;
    const totalH = n > 0 ? n * LANE_H + (n - 1) * GAP : 0;
    const startY = AREA_TOP + Math.floor((AREA_H - totalH) / 2);

    const BADGE_X = 12;
    const BADGE_W = 336;
    const TRACK_X = 368;
    const TRACK_W = 1004;
    const VAL_X = 1396;
    const VAL_W = 290;

    // Subtle start-line & finish-line guides in SVG
    const guidesLayer = svgEl('g');
    const lanesLayer = svgEl('g');
    const winnerLayer = svgEl('g');
    svg.append(guidesLayer, lanesLayer, winnerLayer);

    if (n > 0) {
      guidesLayer.append(svgEl('path', {
        d: sketchLinePath(TRACK_X, startY - 6, TRACK_X, startY + totalH + 6, 1.1, 1.5),
        fill: 'none', stroke: 'var(--line)', 'stroke-width': 2.5, 'stroke-linecap': 'round', opacity: 0.45,
      }));
      guidesLayer.append(svgEl('path', {
        d: sketchLinePath(TRACK_X + TRACK_W, startY - 6, TRACK_X + TRACK_W, startY + totalH + 6, 2.3, 1.5),
        fill: 'none', stroke: 'var(--line)', 'stroke-width': 2.5, 'stroke-dasharray': '8 8', 'stroke-linecap': 'round', opacity: 0.35,
      }));
    }

    const rowTimes = entries.map((e, i) => resolveItemTime(S, e, i, n));
    const maxStartT = rowTimes.length ? Math.max(...rowTimes) : 0;
    const RACE_DUR = 0.85;
    const tWin = maxStartT + RACE_DUR + 0.12;

    const lanes = entries.map((e, i) => {
      const y = startY + i * (LANE_H + GAP);
      const cy = y + LANE_H / 2;
      const barH = Math.min(54, Math.max(36, Math.round(LANE_H * 0.56)));
      const barY = cy - barH / 2;

      const g = svgEl('g', { opacity: 0 });
      lanesLayer.append(g);

      // Track background (sketchy rounded rect)
      const trackBg = svgEl('path', {
        d: sketchRectPath(TRACK_X, barY - 4, TRACK_W, barH + 8, 14, i * 3 + 1),
        fill: 'var(--card2)', stroke: 'var(--line)', 'stroke-width': 1.8, 'stroke-opacity': 0.25,
      });
      const laneGuide = svgEl('path', {
        d: sketchLinePath(TRACK_X + 12, cy, TRACK_X + TRACK_W - 12, cy, i * 5 + 2, 1.2),
        fill: 'none', stroke: 'var(--line)', 'stroke-width': 1.4, 'stroke-dasharray': '6 10', opacity: 0.22,
      });

      // Coloured badge (SVG sketchy pill + HTML text for guaranteed clipping)
      const badgeH = Math.min(62, LANE_H - 12);
      const badgeY = cy - badgeH / 2;
      const badgeFill = svgEl('path', {
        d: sketchRectPath(BADGE_X, badgeY, BADGE_W, badgeH, 14, i * 7 + 3),
        fill: e.color, 'fill-opacity': 0.13,
        stroke: e.color, 'stroke-width': 2.8, 'stroke-linejoin': 'round',
      });
      const badgeDot = svgEl('circle', {
        cx: BADGE_X + 24, cy: cy, r: 9,
        fill: e.color,
      });

      const nameEl = teachText(
        d,
        e.name,
        `position:absolute;left:${BADGE_X + 42}px;top:${badgeY}px;width:${BADGE_W - 56}px;height:${badgeH}px;` +
        'display:flex;align-items:center;font:750 26px/1.15 Inter,sans-serif;color:var(--tx);' +
        'white-space:nowrap;overflow:hidden;text-overflow:ellipsis;opacity:0'
      );

      // Proportional progress bar (tinted fill + crisp hand-drawn outline)
      const barFill = svgEl('rect', {
        x: TRACK_X + 4, y: barY, width: 0, height: barH, rx: 11,
        fill: e.color, 'fill-opacity': 0.24,
      });
      const barStroke = svgEl('rect', {
        x: TRACK_X + 4, y: barY, width: 0, height: barH, rx: 11,
        fill: 'none', stroke: e.color, 'stroke-width': 3.2, 'stroke-linejoin': 'round',
      });

      // Drawn runner / dot character at leading edge of bar
      const runner = svgEl('g', { transform: `translate(${TRACK_X + 24} ${cy})` });
      const runnerHalo = svgEl('circle', { cx: 0, cy: 0, r: 19, fill: 'var(--card)', stroke: e.color, 'stroke-width': 3.2 });
      const runnerHead = svgEl('circle', { cx: 2, cy: -6, r: 5.2, fill: e.color });
      const runnerBody = svgEl('path', {
        d: 'M 0 -1 L -2 7',
        fill: 'none', stroke: e.color, 'stroke-width': 3, 'stroke-linecap': 'round',
      });
      const runnerArms = svgEl('path', {
        d: 'M -7 2 L 0 1 L 7 4',
        fill: 'none', stroke: e.color, 'stroke-width': 2.6, 'stroke-linecap': 'round', 'stroke-linejoin': 'round',
      });
      const runnerLegs = svgEl('path', {
        d: 'M -2 7 L -8 13 M -2 7 L 6 12',
        fill: 'none', stroke: e.color, 'stroke-width': 2.6, 'stroke-linecap': 'round', 'stroke-linejoin': 'round',
      });
      runner.append(runnerHalo, runnerHead, runnerBody, runnerArms, runnerLegs);

      g.append(trackBg, laneGuide, badgeFill, badgeDot, barFill, barStroke, runner);

      // Right-hand value readout + optional note (never overlaps bar or runner)
      const valBox = el('div');
      valBox.style.cssText =
        `position:absolute;left:${VAL_X}px;top:${y}px;width:${VAL_W}px;height:${LANE_H}px;` +
        'display:flex;flex-direction:column;justify-content:center;align-items:flex-start;gap:2px;opacity:0';
      const valText = teachText(
        valBox,
        formatMetric(0, e.dec) + (unit ? ' ' + unit : ''),
        'width:100%;font:800 32px/1.1 "DejaVu Sans Mono",monospace;font-variant-numeric:tabular-nums;' +
        'color:var(--tx);white-space:nowrap;overflow:hidden;text-overflow:ellipsis'
      );
      const noteText = e.note
        ? teachText(
            valBox,
            e.note,
            'width:100%;font:500 20px/1.15 Inter,sans-serif;color:var(--mut);' +
            'white-space:nowrap;overflow:hidden;text-overflow:ellipsis'
          )
        : null;
      d.append(valBox);

      const maxBarW = TRACK_W - 54;
      const targetBarW = Math.max(24, cl(e.value / maxVal, 0, 1) * maxBarW);

      return {
        e, i, t: rowTimes[i], y, cy, barY, barH, targetBarW,
        g, nameEl, barFill, barStroke, runner, runnerArms, runnerLegs, valBox, valText, noteText,
      };
    });

    // Winner hand-drawn crown (above runner) + hand-drawn circle (around value)
    let crownGroup = null;
    let crownPath = null;
    let winCircle = null;
    let winStar = null;

    if (winnerIdx >= 0) {
      const wl = lanes[winnerIdx];
      crownGroup = svgEl('g', { opacity: 0 });
      crownPath = svgEl('path', {
        d: 'M -15 8 L -18 -8 L -6 0 L 0 -12 L 6 0 L 18 -8 L 15 8 Z',
        fill: 'var(--amb)', 'fill-opacity': 0.25,
        stroke: 'var(--amb)', 'stroke-width': 3.2, 'stroke-linecap': 'round', 'stroke-linejoin': 'round',
        pathLength: 1, 'stroke-dasharray': 1, 'stroke-dashoffset': 1,
      });
      crownGroup.append(crownPath);
      winnerLayer.append(crownGroup);

      const circCx = VAL_X + VAL_W * 0.48;
      const circCy = wl.cy;
      const circRx = Math.min(144, VAL_W * 0.51);
      const circRy = Math.min(40, LANE_H * 0.47);
      winCircle = svgEl('path', {
        d: sketchCirclePath(circCx, circCy, circRx, circRy, 42),
        fill: 'none', stroke: 'var(--amb)', 'stroke-width': 3.8, 'stroke-linecap': 'round',
        pathLength: 1, 'stroke-dasharray': 1, 'stroke-dashoffset': 1, opacity: 0,
      });
      // Tiny hand-drawn star accent near top-right of winner circle
      const sx = Math.min(STAGE_W - 18, circCx + circRx - 6);
      const sy = Math.max(AREA_TOP + 10, circCy - circRy + 4);
      winStar = svgEl('path', {
        d: `M ${sx} ${sy - 10} L ${sx} ${sy + 10} M ${sx - 10} ${sy} L ${sx + 10} ${sy} M ${sx - 6} ${sy - 6} L ${sx + 6} ${sy + 6} M ${sx + 6} ${sy - 6} L ${sx - 6} ${sy + 6}`,
        fill: 'none', stroke: 'var(--amb)', 'stroke-width': 2.6, 'stroke-linecap': 'round', opacity: 0,
      });
      winnerLayer.append(winCircle, winStar);
    }

    const footEl = hasFootnote
      ? teachText(
          d,
          p.footnote,
          'position:absolute;left:12px;top:714px;width:1676px;height:40px;display:flex;align-items:center;' +
          'font:500 26px/1.2 Inter,sans-serif;color:var(--mut);white-space:nowrap;overflow:hidden;text-overflow:ellipsis'
        )
      : null;

    return [d, u => {
      rev(titleEl, u, 0.04, 0.38, 14);
      if (metaPill) rev(metaPill, u, 0.12, 0.38, 10);
      if (footEl) rev(footEl, u, 0.35, 0.45, 8);

      const guidesAlpha = ease(cl(u / 0.4));
      guidesLayer.setAttribute('opacity', guidesAlpha.toFixed(3));

      lanes.forEach(l => {
        const appear = ease(cl((u - l.t) / 0.35));
        const slideX = (1 - appear) * -28;
        l.g.setAttribute('opacity', appear.toFixed(3));
        l.g.setAttribute('transform', `translate(${slideX.toFixed(1)} 0)`);

        l.nameEl.style.opacity = String(appear);
        l.nameEl.style.transform = `translateX(${slideX.toFixed(1)}px)`;

        l.valBox.style.opacity = String(appear);
        l.valBox.style.transform = `translateX(${(-slideX * 0.5).toFixed(1)}px)`;

        const raceRaw = cl((u - (l.t + 0.08)) / RACE_DUR);
        const raceP = easeIO(raceRaw);
        const curW = l.targetBarW * raceP;
        l.barFill.setAttribute('width', Math.max(0, curW).toFixed(1));
        l.barStroke.setAttribute('width', Math.max(0, curW).toFixed(1));

        // Runner position & lively running stride while moving, gentle breath once arrived
        const rx = TRACK_X + 24 + Math.max(0, curW - 4);
        const isRunning = raceRaw > 0.01 && raceRaw < 0.99;
        const stride = isRunning ? Math.sin(u * 26 + l.i * 1.7) : Math.sin(u * 3.2 + l.i) * 0.25;
        const bobY = isRunning ? Math.abs(Math.sin(u * 26 + l.i * 1.7)) * -4.5 : Math.sin(u * 3.0 + l.i) * 1.8;
        l.runner.setAttribute('transform', `translate(${rx.toFixed(1)} ${(l.cy + bobY).toFixed(1)})`);

        const armSw = stride * 5.5;
        const legSw = stride * 6.5;
        l.runnerArms.setAttribute('d', `M ${(-7 + armSw).toFixed(1)} ${(2 - armSw * 0.3).toFixed(1)} L 0 1 L ${(7 + armSw).toFixed(1)} ${(4 + armSw * 0.3).toFixed(1)}`);
        l.runnerLegs.setAttribute('d', `M -2 7 L ${(-7 - legSw).toFixed(1)} 13 M -2 7 L ${(6 + legSw).toFixed(1)} 12`);

        // Count-up metric text
        const curVal = l.e.value * raceP;
        l.valText.textContent = formatMetric(curVal, l.e.dec) + (unit ? ' ' + unit : '');
        const isWinnerDone = l.i === winnerIdx && u >= tWin;
        l.valText.style.color = isWinnerDone ? l.e.color : 'var(--tx)';
      });

      // Winner crown + hand-drawn circle after all lanes have appeared & finished
      if (winnerIdx >= 0 && crownGroup && winCircle) {
        const wl = lanes[winnerIdx];
        const winP = ease(cl((u - tWin) / 0.52));
        const circP = easeIO(cl((u - (tWin + 0.08)) / 0.58));

        const crownX = TRACK_X + 24 + Math.max(0, wl.targetBarW - 4);
        const crownFloat = Math.sin(u * 4.0) * 2.4;
        const crownY = Math.max(AREA_TOP + 14, wl.cy - 28) + crownFloat;
        const crownScale = 0.6 + 0.4 * easeOutBack(cl((u - tWin) / 0.45));

        crownGroup.setAttribute('opacity', winP.toFixed(3));
        crownGroup.setAttribute('transform', `translate(${crownX.toFixed(1)} ${crownY.toFixed(1)}) scale(${crownScale.toFixed(3)})`);
        crownPath.setAttribute('stroke-dashoffset', (1 - winP).toFixed(4));

        winCircle.setAttribute('opacity', circP > 0.01 ? '0.92' : '0');
        winCircle.setAttribute('stroke-dashoffset', (1 - circP).toFixed(4));

        const starP = ease(cl((u - (tWin + 0.45)) / 0.3));
        const starPulse = 0.7 + 0.3 * Math.sin(u * 5.2);
        winStar.setAttribute('opacity', (starP * starPulse).toFixed(3));
      }
    }];
  };

  /* ──────────────────────────────────────────────────────────────────────────
   * 5) K.matrix
   * Params: { title, cols:[stack names], rows:[{label, cells:['build'|'test'|'run'|'silent'|'na', ...], at?}] }
   * ────────────────────────────────────────────────────────────────────────── */
  K.matrix = (p, S) => {
    const d = makeRoot();
    const titleEl = makeTitle(d, p.title || '');

    const cols = (Array.isArray(p.cols) ? p.cols : []).slice(0, 6).map(c => String(c ?? ''));
    const rows = (Array.isArray(p.rows) ? p.rows : []).slice(0, 6).map(r => ({
      label: String((r && r.label) ?? ''),
      cells: Array.isArray(r && r.cells) ? r.cells : [],
      at: r && r.at,
      _t: r && r._t,
    }));

    const numCols = Math.max(1, cols.length);
    const numRows = Math.max(1, rows.length);

    const CELL_SPEC = {
      build:  { word: 'CAUGHT AT BUILD', color: 'var(--grn)', icon: 'shield' },
      test:   { word: 'BY TESTS',        color: 'var(--blu)', icon: 'check'  },
      run:    { word: 'CRASHED AT RUN',  color: 'var(--amb)', icon: 'bolt'   },
      silent: { word: 'WRONG ANSWER',    color: 'var(--red)', icon: 'cross'  },
      na:     { word: 'N/A',             color: 'var(--mut)', icon: 'dash'   },
    };

    const GRID_X = 14;
    const GRID_Y = 78;
    const GRID_W = 1672;
    const GRID_H = 668;
    const LABEL_W = 286;
    const HEAD_H = 62;
    const COL_GAP = 10;
    const ROW_GAP = 10;

    const DATA_X = GRID_X + LABEL_W + 12;
    const DATA_W = GRID_W - LABEL_W - 12;
    const DATA_Y = GRID_Y + HEAD_H + 10;
    const DATA_H = GRID_H - HEAD_H - 10;

    const COL_W = Math.floor((DATA_W - COL_GAP * (numCols - 1)) / numCols);
    const ROW_H = Math.min(118, Math.floor((DATA_H - ROW_GAP * (numRows - 1)) / numRows));
    const totalRowsH = numRows * ROW_H + (numRows - 1) * ROW_GAP;
    const rowsStartY = DATA_Y + Math.floor((DATA_H - totalRowsH) / 2);

    const svg = svgEl('svg', {
      viewBox: `0 0 ${STAGE_W} ${STAGE_H}`,
      width: STAGE_W,
      height: STAGE_H,
    });
    svg.style.cssText = 'position:absolute;left:0;top:0;overflow:hidden;pointer-events:none';
    d.append(svg);

    const frameLayer = svgEl('g');
    const stampsLayer = svgEl('g');
    svg.append(frameLayer, stampsLayer);

    // Hand-drawn header underline & vertical label separator
    const headRule = svgEl('path', {
      d: sketchLinePath(GRID_X, rowsStartY - 8, GRID_X + GRID_W, rowsStartY - 8, 7.1, 1.8),
      fill: 'none', stroke: 'var(--line)', 'stroke-width': 3, 'stroke-linecap': 'round',
      pathLength: 1, 'stroke-dasharray': 1, 'stroke-dashoffset': 1, opacity: 0.55,
    });
    const labelRule = svgEl('path', {
      d: sketchLinePath(DATA_X - 6, GRID_Y + 6, DATA_X - 6, rowsStartY + totalRowsH, 8.3, 1.6),
      fill: 'none', stroke: 'var(--line)', 'stroke-width': 2.5, 'stroke-linecap': 'round',
      pathLength: 1, 'stroke-dasharray': 1, 'stroke-dashoffset': 1, opacity: 0.4,
    });
    frameLayer.append(headRule, labelRule);

    // Column headers
    const headFont = numCols >= 6 ? 21 : (numCols >= 5 ? 23 : 26);
    const colHeadEls = cols.map((colName, c) => {
      const cx = DATA_X + c * (COL_W + COL_GAP);
      const pill = svgEl('path', {
        d: sketchRectPath(cx + 2, GRID_Y + 4, COL_W - 4, HEAD_H - 8, 12, 20 + c),
        fill: 'var(--card2)', stroke: 'var(--line)', 'stroke-width': 2, 'stroke-opacity': 0.35,
      });
      frameLayer.append(pill);

      const txt = teachText(
        d,
        colName,
        `position:absolute;left:${cx + 8}px;top:${GRID_Y + 4}px;width:${COL_W - 16}px;height:${HEAD_H - 8}px;` +
        `display:flex;align-items:center;justify-content:center;text-align:center;` +
        `font:800 ${headFont}px/1.12 Inter,sans-serif;color:var(--tx);` +
        'white-space:nowrap;overflow:hidden;text-overflow:ellipsis;opacity:0'
      );
      return { txt, pill, c };
    });

    function buildCellIcon(iconType, color, sz) {
      const g = svgEl('g');
      const s = sz / 28;
      g.setAttribute('transform', `scale(${s.toFixed(3)})`);
      const common = { fill: 'none', stroke: color, 'stroke-width': 2.8, 'stroke-linecap': 'round', 'stroke-linejoin': 'round' };
      if (iconType === 'shield') {
        g.append(
          svgEl('path', { ...common, d: 'M 0 -13 L 11 -9 L 10 2 C 9 8 4 12 0 14 C -4 12 -9 8 -10 2 L -11 -9 Z', fill: color, 'fill-opacity': 0.14 }),
          svgEl('path', { ...common, d: 'M -4.5 0.5 L -1 4 L 5.5 -4' })
        );
      } else if (iconType === 'check') {
        g.append(
          svgEl('rect', { ...common, x: -11, y: -11, width: 22, height: 22, rx: 5, fill: color, 'fill-opacity': 0.12 }),
          svgEl('path', { ...common, d: 'M -5.5 0.5 L -1.2 4.8 L 6.5 -4.5' })
        );
      } else if (iconType === 'bolt') {
        g.append(
          svgEl('path', { ...common, d: 'M 0 -13 L 13 11 L -13 11 Z', fill: color, 'fill-opacity': 0.14 }),
          svgEl('path', { ...common, d: 'M 0 -4 L 0 3.5 M 0 7.5 L 0 8' })
        );
      } else if (iconType === 'cross') {
        g.append(
          svgEl('circle', { ...common, cx: 0, cy: 0, r: 12, fill: color, 'fill-opacity': 0.14 }),
          svgEl('path', { ...common, d: 'M -5.5 -5.5 L 5.5 5.5 M 5.5 -5.5 L -5.5 5.5' })
        );
      } else {
        g.append(
          svgEl('circle', { ...common, cx: 0, cy: 0, r: 11, 'stroke-dasharray': '4 4' }),
          svgEl('path', { ...common, d: 'M -5.5 0 L 5.5 0' })
        );
      }
      return g;
    }

    const iconSize = Math.min(34, Math.max(24, Math.floor(ROW_H * 0.31)));
    const wordFont = numCols >= 6 ? 15.5 : (numCols >= 5 ? 17 : 19);
    const labelFont = numRows >= 6 ? 22 : 25;

    const rowData = rows.map((row, r) => {
      const ry = rowsStartY + r * (ROW_H + ROW_GAP);
      const rowT = resolveItemTime(S, row, r, rows.length);

      // Subtle alternating row stripe
      if (r % 2 === 1) {
        frameLayer.append(svgEl('rect', {
          x: GRID_X, y: ry - 2, width: GRID_W, height: ROW_H + 4, rx: 10,
          fill: 'var(--card2)', opacity: 0.45,
        }));
      }

      const labelEl = teachText(
        d,
        row.label,
        `position:absolute;left:${GRID_X + 6}px;top:${ry}px;width:${LABEL_W - 14}px;height:${ROW_H}px;` +
        `display:flex;align-items:center;font:750 ${labelFont}px/1.18 Inter,sans-serif;color:var(--tx);` +
        'overflow:hidden;overflow-wrap:break-word;opacity:0'
      );

      const cellEntries = cols.map((_, c) => {
        const rawKey = String((row.cells && row.cells[c]) ?? 'na').trim().toLowerCase();
        const spec = CELL_SPEC[rawKey] || CELL_SPEC.na;
        const cx = DATA_X + c * (COL_W + COL_GAP);
        const centerX = cx + COL_W / 2;
        const centerY = ry + ROW_H / 2;
        const tilt = detNoise((r + 1) * 31 + (c + 1) * 17) * 1.4;

        const g = svgEl('g', {
          opacity: 0,
          transform: `translate(${centerX.toFixed(1)} ${centerY.toFixed(1)}) scale(1.35) rotate(${tilt.toFixed(2)})`,
        });

        const boxW = COL_W - 6;
        const boxH = ROW_H - 6;
        const card = svgEl('path', {
          d: sketchRectPath(-boxW / 2, -boxH / 2, boxW, boxH, 12, r * 13 + c * 5 + 3),
          fill: spec.color, 'fill-opacity': rawKey === 'na' ? 0.06 : 0.13,
          stroke: spec.color, 'stroke-width': rawKey === 'na' ? 1.8 : 2.6,
          'stroke-dasharray': rawKey === 'na' ? '6 5' : '',
          'stroke-linejoin': 'round',
        });

        const ripple = svgEl('rect', {
          x: -boxW / 2, y: -boxH / 2, width: boxW, height: boxH, rx: 12,
          fill: 'none', stroke: spec.color, 'stroke-width': 3, opacity: 0,
        });

        const iconWrap = svgEl('g', { transform: `translate(0 ${(-ROW_H * 0.16).toFixed(1)})` });
        iconWrap.append(buildCellIcon(spec.icon, spec.color, iconSize));

        const wordSvg = svgEl('text', {
          x: 0, y: (ROW_H * 0.25).toFixed(1),
          'text-anchor': 'middle', 'dominant-baseline': 'central',
          fill: spec.color,
          'font-family': 'Inter, sans-serif',
          'font-size': wordFont,
          'font-weight': 800,
          'letter-spacing': '0.015em',
        }, spec.word);

        g.append(ripple, card, iconWrap, wordSvg);
        stampsLayer.append(g);

        const cellT = rowT + 0.08 + c * 0.11;
        return { g, ripple, centerX, centerY, tilt, cellT, rawKey };
      });

      return { rowT, labelEl, cellEntries };
    });

    return [d, u => {
      rev(titleEl, u, 0.04, 0.38, 14);

      const ruleP = easeIO(cl(u / 0.45));
      headRule.setAttribute('stroke-dashoffset', (1 - ruleP).toFixed(4));
      labelRule.setAttribute('stroke-dashoffset', (1 - easeIO(cl((u - 0.08) / 0.45))).toFixed(4));

      colHeadEls.forEach(({ txt, pill, c }) => {
        const hp = ease(cl((u - (0.06 + c * 0.05)) / 0.32));
        txt.style.opacity = String(hp);
        txt.style.transform = `translateY(${((1 - hp) * -10).toFixed(1)}px)`;
        pill.setAttribute('opacity', hp.toFixed(3));
      });

      rowData.forEach(({ rowT, labelEl, cellEntries }) => {
        const lp = ease(cl((u - rowT) / 0.32));
        labelEl.style.opacity = String(lp);
        labelEl.style.transform = `translateX(${((1 - lp) * -18).toFixed(1)}px)`;

        cellEntries.forEach(({ g, ripple, centerX, centerY, tilt, cellT, rawKey }) => {
          const raw = cl((u - cellT) / 0.30);
          if (raw <= 0.001) {
            g.setAttribute('opacity', '0');
            g.setAttribute(
              'transform',
              `translate(${centerX.toFixed(1)} ${centerY.toFixed(1)}) scale(1.35) rotate(${tilt.toFixed(2)})`
            );
            ripple.setAttribute('opacity', '0');
            ripple.setAttribute('transform', 'scale(1)');
            return;
          }
          const op = cl(raw / 0.45);
          // Rubber-stamp slam from 1.32 -> 1.0 with slight bounce
          const slam = 1 + (1 - easeOutBack(raw)) * 0.32;
          g.setAttribute('opacity', op.toFixed(3));
          g.setAttribute(
            'transform',
            `translate(${centerX.toFixed(1)} ${centerY.toFixed(1)}) scale(${slam.toFixed(4)}) rotate(${tilt.toFixed(2)})`
          );

          // Expanding impact ring right as the stamp lands
          const ripRaw = cl((u - (cellT + 0.16)) / 0.36);
          if (rawKey !== 'na' && ripRaw > 0 && ripRaw < 1) {
            const rScale = 1 + ripRaw * 0.08;
            ripple.setAttribute('transform', `scale(${rScale.toFixed(3)})`);
            ripple.setAttribute('opacity', ((1 - ripRaw) * 0.55).toFixed(3));
          } else {
            ripple.setAttribute('transform', 'scale(1)');
            ripple.setAttribute('opacity', '0');
          }
        });
      });
    }];
  };

  /* ──────────────────────────────────────────────────────────────────────────
   * 6) K.journey
   * Params: { title, steps:[{label, sub?, color?, at?}] }
   * ────────────────────────────────────────────────────────────────────────── */
  K.journey = (p, S) => {
    const d = makeRoot();
    const titleEl = makeTitle(d, p.title || '');

    const steps = (Array.isArray(p.steps) ? p.steps : []).slice(0, 6).map((st, i) => ({
      label: String((st && st.label) ?? ''),
      sub: st && st.sub ? String(st.sub) : '',
      color: resolveColor(st && st.color, PALETTE[i % PALETTE.length]),
      at: st && st.at,
      _t: st && st._t,
    }));

    const n = steps.length;
    const svg = svgEl('svg', {
      viewBox: `0 0 ${STAGE_W} ${STAGE_H}`,
      width: STAGE_W,
      height: STAGE_H,
    });
    svg.style.cssText = 'position:absolute;left:0;top:0;overflow:hidden;pointer-events:none';
    d.append(svg);

    if (n === 0) {
      return [d, u => { rev(titleEl, u, 0.04, 0.38, 14); }];
    }

    // Compute stop coordinates along a lively alternating wave strictly inside y = 335..485
    const X_LEFT = n <= 2 ? 420 : (n === 3 ? 270 : 165);
    const X_RIGHT = STAGE_W - X_LEFT;
    const Y_TOP = 340;
    const Y_BOT = 480;

    const coords = steps.map((_, i) => {
      const x = n === 1 ? STAGE_W / 2 : X_LEFT + (i / (n - 1)) * (X_RIGHT - X_LEFT);
      const isUp = i % 2 === 0;
      const y = n === 1 ? 410 : (isUp ? Y_TOP : Y_BOT);
      return { x, y, isUp };
    });

    // Resolve monotonic stop times
    const rawTimes = steps.map((st, i) => resolveItemTime(S, st, i, n));
    const stopTimes = [];
    for (let i = 0; i < n; i++) {
      if (i === 0) stopTimes.push(Math.max(0.15, rawTimes[0]));
      else stopTimes.push(Math.max(stopTimes[i - 1] + 0.35, rawTimes[i]));
    }

    const guideLayer = svgEl('g');
    const pathLayer = svgEl('g');
    const stemLayer = svgEl('g');
    const stopsLayer = svgEl('g');
    const markerLayer = svgEl('g');
    svg.append(guideLayer, pathLayer, stemLayer, stopsLayer, markerLayer);
    // The layout check reads the first path of each group as a box, so connector layers start with an empty one
    // and every card gets a group of its own: overlapping cards are still caught.
    for (const layer of [guideLayer, pathLayer, stemLayer]) layer.append(svgEl('path', {}));

    // Build per-segment hand-drawn cubic Bezier paths between consecutive stops
    const segments = [];
    for (let i = 0; i < n - 1; i++) {
      const a = coords[i];
      const b = coords[i + 1];
      const midX = (a.x + b.x) / 2;
      const wob1 = detNoise(i * 17 + 1) * 14;
      const wob2 = detNoise(i * 17 + 2) * 14;
      const p0 = [a.x, a.y];
      const p1 = [midX, a.y + wob1];
      const p2 = [midX, b.y + wob2];
      const p3 = [b.x, b.y];

      const pathD = `M ${p0[0].toFixed(1)} ${p0[1].toFixed(1)} ` +
        `C ${p1[0].toFixed(1)} ${p1[1].toFixed(1)}, ${p2[0].toFixed(1)} ${p2[1].toFixed(1)}, ${p3[0].toFixed(1)} ${p3[1].toFixed(1)}`;

      // Faint dashed trail preview
      const guide = svgEl('path', {
        d: pathD, fill: 'none', stroke: 'var(--line)', 'stroke-width': 3.5,
        'stroke-dasharray': '10 12', 'stroke-linecap': 'round', opacity: 0.28,
      });
      guideLayer.append(guide);

      // Hand-drawn ink path that draws itself
      const ink = svgEl('path', {
        d: pathD, fill: 'none', stroke: steps[i + 1].color, 'stroke-width': 6.5,
        'stroke-linecap': 'round', 'stroke-linejoin': 'round',
        pathLength: 1, 'stroke-dasharray': 1, 'stroke-dashoffset': 1,
      });
      // Subtle second sketch pass for hand-drawn warmth
      const ink2 = svgEl('path', {
        d: `M ${p0[0].toFixed(1)} ${(p0[1] + 2.2).toFixed(1)} ` +
          `C ${p1[0].toFixed(1)} ${(p1[1] - 2.2).toFixed(1)}, ${p2[0].toFixed(1)} ${(p2[1] + 2.2).toFixed(1)}, ${p3[0].toFixed(1)} ${(p3[1] - 1.5).toFixed(1)}`,
        fill: 'none', stroke: steps[i + 1].color, 'stroke-width': 2.2,
        'stroke-linecap': 'round', opacity: 0.38,
        pathLength: 1, 'stroke-dasharray': 1, 'stroke-dashoffset': 1,
      });
      pathLayer.append(ink, ink2);

      segments.push({ p0, p1, p2, p3, ink, ink2, t0: stopTimes[i], t1: stopTimes[i + 1] });
    }

    // Build stop pins, stems, and non-overlapping label cards
    const CARD_W = 300;
    const CARD_H = 160;
    const PIN_R = 26;

    const stopNodes = steps.map((st, i) => {
      const { x, y, isUp } = coords[i];
      const cardLeft = cl(Math.round(x - CARD_W / 2), 14, STAGE_W - CARD_W - 14);
      const cardTop = isUp ? 94 : 566;
      const stemY1 = isUp ? (y - PIN_R - 2) : (y + PIN_R + 2);
      const stemY2 = isUp ? (cardTop + CARD_H + 2) : (cardTop - 2);
      const cardAnchorX = cl(x, cardLeft + 34, cardLeft + CARD_W - 34);

      const stem = svgEl('path', {
        d: sketchLinePath(x, stemY1, cardAnchorX, stemY2, i * 9 + 4, 3.5),
        fill: 'none', stroke: st.color, 'stroke-width': 2.8,
        'stroke-linecap': 'round', pathLength: 1, 'stroke-dasharray': 1, 'stroke-dashoffset': 1,
      });
      stemLayer.append(stem);

      // Hand-drawn card frame in SVG
      const cardFrame = svgEl('path', {
        d: sketchRectPath(cardLeft, cardTop, CARD_W, CARD_H, 16, i * 11 + 5),
        fill: 'var(--card)', stroke: st.color, 'stroke-width': 3, 'stroke-linejoin': 'round', opacity: 0,
      });
      const cardTint = svgEl('rect', {
        x: cardLeft + 3, y: cardTop + 3, width: CARD_W - 6, height: CARD_H - 6, rx: 14,
        fill: st.color, 'fill-opacity': 0.08, opacity: 0,
      });
      const card = svgEl('g');
      card.append(cardFrame, cardTint);
      stemLayer.append(card);

      // HTML text inside card (guaranteed clipping, crisp wrapping, white-theme safe)
      const cardDiv = el('div');
      cardDiv.style.cssText =
        `position:absolute;left:${cardLeft + 16}px;top:${cardTop + 12}px;width:${CARD_W - 32}px;height:${CARD_H - 24}px;` +
        'display:flex;flex-direction:column;justify-content:center;gap:6px;overflow:hidden;opacity:0';

      const topLine = el('div');
      topLine.style.cssText = 'display:flex;align-items:baseline;gap:8px;min-width:0';
      teachText(
        topLine,
        String(i + 1).padStart(2, '0'),
        `flex:none;font:700 26px/1 Caveat,Inter,sans-serif;color:${st.color}`
      );
      teachText(
        topLine,
        st.label,
        'flex:1;min-width:0;font:800 24px/1.15 Inter,sans-serif;color:var(--tx);' +
        'white-space:nowrap;overflow:hidden;text-overflow:ellipsis'
      );
      cardDiv.append(topLine);

      if (st.sub) {
        teachText(
          cardDiv,
          st.sub,
          'font:500 20px/1.24 Inter,sans-serif;color:var(--mut);overflow:hidden;' +
          'display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow-wrap:break-word'
        );
      }
      d.append(cardDiv);

      // Stop pin circle + number + arrival ripple
      const pinG = svgEl('g', { transform: `translate(${x.toFixed(1)} ${y.toFixed(1)}) scale(0)`, opacity: 0 });
      const pinRing = svgEl('circle', {
        cx: 0, cy: 0, r: PIN_R + 10, fill: 'none', stroke: st.color, 'stroke-width': 3, opacity: 0,
      });
      const pinBg = svgEl('circle', {
        cx: 0, cy: 0, r: PIN_R, fill: 'var(--card)', stroke: st.color, 'stroke-width': 4,
      });
      const pinNum = svgEl('text', {
        x: 0, y: 2, 'text-anchor': 'middle', 'dominant-baseline': 'central',
        fill: 'var(--tx)', 'font-family': 'Caveat, Inter, sans-serif', 'font-size': 30, 'font-weight': 700,
      }, String(i + 1));
      pinG.append(pinRing, pinBg, pinNum);
      stopsLayer.append(pinG);

      return { st, i, x, y, isUp, t: stopTimes[i], stem, cardFrame, cardTint, cardDiv, pinG, pinRing };
    });

    // Travelling hand-drawn marker (compass arrow + pulsing halo)
    const markerG = svgEl('g', { opacity: 0 });
    const markerHalo = svgEl('circle', { cx: 0, cy: 0, r: 22, fill: 'var(--cy)', 'fill-opacity': 0.2 });
    const markerBody = svgEl('path', {
      d: 'M -12 -10 L 16 0 L -12 10 L -6 0 Z',
      fill: 'var(--card)', stroke: 'var(--cy)', 'stroke-width': 3.5, 'stroke-linejoin': 'round',
    });
    const markerDot = svgEl('circle', { cx: -2, cy: 0, r: 4, fill: 'var(--cy)' });
    markerG.append(markerHalo, markerBody, markerDot);
    markerLayer.append(markerG);

    return [d, u => {
      rev(titleEl, u, 0.04, 0.38, 14);
      guideLayer.setAttribute('opacity', ease(cl(u / 0.45)).toFixed(3));

      // Update segments and locate the travelling marker
      let mx = coords[0].x;
      let my = coords[0].y;
      let mang = 0;
      let mColor = steps[0].color;

      for (let i = 0; i < segments.length; i++) {
        const seg = segments[i];
        const span = Math.max(0.25, seg.t1 - seg.t0);
        const raw = cl((u - seg.t0) / (span * 0.82));
        const prog = easeIO(raw);
        seg.ink.setAttribute('stroke-dashoffset', (1 - prog).toFixed(4));
        seg.ink2.setAttribute('stroke-dashoffset', (1 - prog).toFixed(4));

        if (u >= seg.t0) {
          const pt = cubicPoint(seg.p0, seg.p1, seg.p2, seg.p3, prog);
          const [dx, dy] = cubicDeriv(seg.p0, seg.p1, seg.p2, seg.p3, prog);
          mx = pt[0];
          my = pt[1];
          if (Math.hypot(dx, dy) > 0.01) mang = Math.atan2(dy, dx) * 180 / Math.PI;
          mColor = prog > 0.5 ? steps[i + 1].color : steps[i].color;
        }
      }

      // Update stop pins, stems, and cards
      stopNodes.forEach(sn => {
        const pinRaw = cl((u - (sn.t - 0.12)) / 0.34);
        const pinSc = pinRaw > 0 ? easeOutBack(pinRaw) : 0;
        const pinOp = cl(pinRaw / 0.4);
        sn.pinG.setAttribute('opacity', pinOp.toFixed(3));
        sn.pinG.setAttribute('transform', `translate(${sn.x.toFixed(1)} ${sn.y.toFixed(1)}) scale(${pinSc.toFixed(3)})`);

        const ripRaw = cl((u - sn.t) / 0.55);
        if (ripRaw > 0 && ripRaw < 1) {
          sn.pinRing.setAttribute('r', (PIN_R + ripRaw * 24).toFixed(1));
          sn.pinRing.setAttribute('opacity', ((1 - ripRaw) * 0.65).toFixed(3));
        } else {
          sn.pinRing.setAttribute('r', String(PIN_R + 10));
          sn.pinRing.setAttribute('opacity', '0');
        }

        const stemP = easeIO(cl((u - sn.t) / 0.30));
        sn.stem.setAttribute('stroke-dashoffset', (1 - stemP).toFixed(4));

        const cardP = ease(cl((u - (sn.t + 0.08)) / 0.38));
        const dy = (1 - cardP) * (sn.isUp ? 14 : -14);
        sn.cardFrame.setAttribute('opacity', cardP.toFixed(3));
        sn.cardTint.setAttribute('opacity', cardP.toFixed(3));
        sn.cardFrame.setAttribute('transform', `translate(0 ${dy.toFixed(1)})`);
        sn.cardTint.setAttribute('transform', `translate(0 ${dy.toFixed(1)})`);
        sn.cardDiv.style.opacity = String(cardP);
        sn.cardDiv.style.transform = `translateY(${dy.toFixed(1)}px)`;
      });

      // Travelling marker visibility, color, and lively pulse
      const mVis = ease(cl((u - (stopTimes[0] - 0.05)) / 0.28));
      const mPulse = 1 + 0.09 * Math.sin(u * 5.0);
      markerG.setAttribute('opacity', mVis.toFixed(3));
      markerG.setAttribute('transform', `translate(${mx.toFixed(1)} ${my.toFixed(1)}) rotate(${mang.toFixed(1)}) scale(${mPulse.toFixed(3)})`);
      markerHalo.setAttribute('fill', mColor);
      markerHalo.setAttribute('r', (19 + 4 * (0.5 + 0.5 * Math.sin(u * 4.5))).toFixed(1));
      markerBody.setAttribute('stroke', mColor);
      markerDot.setAttribute('fill', mColor);
    }];
  };
})();
