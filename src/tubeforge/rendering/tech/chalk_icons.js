/* TubeForge monoline icons. Coordinates are in a 100 × 100 viewBox. */
window.ChalkIcons=(()=>{
  const shapes={
    car:['M10 65 L16 43 Q21 35 32 35 H69 Q77 35 84 52 L91 57 V72 H10 Z','M29 72 A9 9 0 1 0 28.9 72 M73 72 A9 9 0 1 0 72.9 72 M24 43 H72'],
    packet:['M12 26 L50 10 L88 26 V73 L50 90 L12 73 Z','M12 26 L50 43 L88 26 M50 43 V90'],
    pot:['M17 38 Q17 83 50 85 Q83 83 83 38 Z','M12 35 Q50 28 88 35 M35 22 Q50 15 65 22 M9 45 H17 M83 45 H91'],
    person:['M50 10 A15 15 0 1 1 49.9 10','M24 87 Q25 57 50 57 Q75 57 76 87'],
    crowd:['M50 15 A12 12 0 1 1 49.9 15','M30 85 Q30 56 50 56 Q70 56 70 85','M20 22 A9 9 0 1 1 19.9 22','M80 22 A9 9 0 1 1 79.9 22','M7 77 Q7 50 24 50','M93 77 Q93 50 76 50'],
    laptop:['M19 18 H81 V68 H19 Z','M10 80 H90 L82 69 H18 Z'],
    browser:['M10 17 H90 V83 H10 Z','M10 34 H90','M20 25 H22 M30 25 H32 M40 25 H42'],
    agent:['M22 35 Q22 20 38 20 H62 Q78 20 78 35 V75 H22 Z','M50 20 V9 M43 9 H57','M34 45 H38 M62 45 H66','M35 62 Q50 72 65 62'],
    'neural-net':['M16 20 L50 12 L84 25 L50 50 L16 20 L16 80 L50 50 L84 75 L50 88 L16 80','M50 12 L50 50 L50 88 M84 25 L84 75'],
    database:['M15 22 C15 6 85 6 85 22 C85 38 15 38 15 22 Z','M15 22 V75 C15 91 85 91 85 75 V22','M15 49 C15 65 85 65 85 49'],
    server:['M15 12 H85 V40 H15 Z M15 46 H85 V74 H15 Z','M25 26 H28 M25 60 H28 M40 26 H75 M40 60 H75'],
    queue:['M10 35 H27 V65 H10 Z M33 35 H50 V65 H33 Z M56 35 H73 V65 H56 Z','M78 50 H94 M87 43 L94 50 L87 57'],
    coin:['M50 9 A41 41 0 1 1 49.9 9','M61 32 Q50 23 40 32 Q29 42 50 49 Q70 56 59 68 Q49 77 37 68 M50 21 V79'],
    bell:['M25 68 H75 L68 58 V42 Q68 23 50 23 Q32 23 32 42 V58 Z','M44 78 Q50 87 56 78 M50 23 V13'],
    doc:['M22 10 H60 L78 28 V90 H22 Z','M60 10 V28 H78 M33 43 H67 M33 55 H67 M33 67 H59'],
    notepad:['M20 15 H80 V90 H20 Z','M31 9 V23 M50 9 V23 M69 9 V23 M32 40 H68 M32 53 H68 M32 66 H60'],
    lock:['M24 45 H76 V88 H24 Z','M34 45 V30 A16 16 0 0 1 66 30 V45 M50 60 V73'],
    cloud:['M24 75 H75 Q91 75 91 60 Q91 46 75 45 Q70 23 50 23 Q31 23 26 42 Q9 42 9 59 Q9 75 24 75 Z'],
    arrow:['M10 50 H87 M66 28 L88 50 L66 72'],check:['M12 52 L39 78 L88 20'],cross:['M20 20 L80 80 M80 20 L20 80']
  };
  function build(name){if(!shapes[name])return null;const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg');svg.setAttribute('viewBox','0 0 100 100');svg.setAttribute('fill','none');svg.setAttribute('stroke','currentColor');svg.setAttribute('stroke-width','4');svg.setAttribute('stroke-linecap','round');svg.setAttribute('stroke-linejoin','round');for(const d of shapes[name]){const path=document.createElementNS(ns,'path');path.setAttribute('d',d);path.setAttribute('pathLength','1');path.setAttribute('stroke-dasharray','1');svg.append(path)}return svg}
  function draw(svg,progress){const paths=[...svg.querySelectorAll('path')];paths.forEach((p,i)=>p.setAttribute('stroke-dashoffset',String(1-Math.max(0,Math.min(1,progress*paths.length-i)))))}
  return {build,draw,names:Object.keys(shapes)};
})();
