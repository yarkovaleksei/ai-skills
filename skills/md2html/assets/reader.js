(() => {
  const root = document.documentElement;
  const ru = root.lang === 'ru';
  const byId = id => document.getElementById(id);
  const items = [...document.querySelectorAll('#toc-nav a')];
  const anchors = items.map(a => byId(a.hash ? decodeURIComponent(a.hash.slice(1)) : ''));
  const mobile = matchMedia('(max-width: 900px)');
  const menu = byId('toc-toggle');
  function drawer(open) {
    document.body.classList.toggle('toc-open', open);
    menu.setAttribute('aria-expanded', String(open));
    byId('toc').inert = mobile.matches && !open;
    if (open) document.querySelector('.toc-close').focus();
  }
  menu.addEventListener('click', () => drawer(true));
  for (const selector of ['.toc-close', '.toc-backdrop', '#toc-nav']) {
    document.querySelector(selector).addEventListener('click', () => drawer(false));
  }
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && document.body.classList.contains('toc-open')) {
      drawer(false);
      menu.focus();
    }
  });
  mobile.addEventListener('change', () => drawer(false));
  drawer(false);
  byId('print').addEventListener('click', () => window.print());
  let active;
  function track() {
    const max = root.scrollHeight - root.clientHeight;
    byId('scroll-progress').style.width = (max > 0 ? scrollY / max * 100 : 0) + '%';
    const current = items[anchors.findLastIndex(h => h && h.getBoundingClientRect().top <= 110)] || items[0];
    if (active === current) return;
    if (active) active.classList.remove('active');
    active = current;
    active?.classList.add('active');
    if (!mobile.matches && active) {
      const nav = byId('toc');
      const dy = active.getBoundingClientRect().top - nav.getBoundingClientRect().top;
      if (dy < 0 || dy + active.offsetHeight > nav.clientHeight)
        nav.scrollTop += dy - nav.clientHeight / 2;
    }
  }
  addEventListener('scroll', track, {passive: true});
  addEventListener('resize', track);
  track();

  function icon(name) {
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    const use = document.createElementNS(svg.namespaceURI, 'use');
    svg.setAttribute('class', 'icon');
    svg.setAttribute('viewBox', '0 0 24 24');
    use.setAttribute('href', '#i-' + name);
    svg.append(use);
    return svg;
  }
  for (const h of document.querySelectorAll('main :is(h2,h3)[id]')) {
    const link = document.createElement('a');
    link.href = '#' + h.id;
    link.className = 'anchor';
    link.setAttribute('aria-label', ru ? 'Ссылка на раздел' : 'Permalink');
    link.append(icon('link'));
    h.append(link);
  }
  for (const code of document.querySelectorAll('pre > code')) {
    const btn = document.createElement('button');
    btn.className = 'copy-btn';
    btn.title = ru ? 'Копировать код' : 'Copy code';
    btn.setAttribute('aria-label', btn.title);
    btn.append(icon('copy'));
    btn.addEventListener('click', async () => {
      try {
        await navigator.clipboard.writeText(code.textContent);
        btn.replaceChildren(icon('check'));
        setTimeout(() => btn.replaceChildren(icon('copy')), 1500);
      } catch {
        const range = document.createRange();
        range.selectNodeContents(code);
        getSelection().removeAllRanges();
        getSelection().addRange(range);
      }
    });
    code.parentNode.append(btn);
  }

  // Рисунок отображается как изображение. При ошибке исходная схема остаётся читаемой.
  const blocks = [...document.querySelectorAll('pre.mermaid')];
  const narrow = matchMedia('(max-width: 650px)');
  narrow.addEventListener('change', () => draw());
  let revision = 0;
  async function draw() {
    if (!blocks.length || !window.mermaid) return;
    const run = ++revision;
    const dark = root.dataset.theme === 'dark';
    mermaid.initialize({
      startOnLoad:false, securityLevel:'strict', suppressErrorRendering:true,
      theme:'base', htmlLabels:false, flowchart:{htmlLabels:false,curve:'basis'},
      themeVariables:{
        fontFamily:'system-ui, sans-serif', fontSize:'16px',
        primaryColor:dark?'#44291f':'#fff1e5', primaryBorderColor:dark?'#eea47b':'#d57f5b',
        primaryTextColor:dark?'#fff3ea':'#44271b', lineColor:dark?'#e1ac90':'#93533e',
        darkMode:dark
      }
    });
    for (const [i, block] of blocks.entries()) {
      try {
        // На телефоне перестраиваем только добавленную обзорную схему.
        const overview = block.parentElement.classList.contains('overview');
        const source = narrow.matches && overview
          ? block.textContent.replace(/^(flowchart|graph) LR\b/, '$1 TD')
          : block.textContent;
        const result = await mermaid.render('plot' + run + 'x' + i, source);
        if (revision !== run) return;
        const img = new Image();
        img.alt = block.previousElementSibling.textContent;
        img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(result.svg);
        await img.decode();
        if (revision !== run) return;
        block.parentElement.querySelector('img')?.remove();
        block.after(img);
        block.hidden = true;
      } catch {
        if (revision !== run) return;
        block.parentElement.querySelector('img')?.remove();
        block.hidden = false;
      }
    }
    track();
  }
  function apply(theme) {
    root.dataset.theme = theme;
    byId('theme-icon-use').setAttribute('href', theme === 'dark' ? '#i-sun' : '#i-moon');
    draw();
  }
  let theme = matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  try { theme = localStorage.getItem('md2html-theme') || theme; } catch {}
  apply(theme);
  byId('theme-toggle').addEventListener('click', () => {
    const next = root.dataset.theme === 'dark' ? 'light' : 'dark';
    apply(next);
    try { localStorage.setItem('md2html-theme', next); } catch {}
  });
})();
