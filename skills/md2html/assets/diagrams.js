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
      block.parentElement.querySelector('.plot')?.remove();
      const plot = button(tr('Открыть схему', 'Open diagram'), img,
        () => viewMedia(img, source, result.svg), 'plot');
      plot.append(icon('expand'));
      block.after(plot);
      block.hidden = true;
    } catch {
      if (revision !== run) return;
      block.parentElement.querySelector('.plot')?.remove();
      block.hidden = false;
    }
  }
  track();
}

const gallery = [...main.querySelectorAll('.illustration img')];
for (const img of gallery) {
  const open = () => viewMedia(img);
  const title = tr('Увеличить изображение', 'Enlarge image');
  const link = img.closest('a[href]');
  if (link) {
    // Клик по иллюстрации-ссылке сохраняет исходное назначение.
    link.after(button(title, icon('expand'), open));
  } else {
    const trigger = button(title + ' · ' + img.alt, icon('expand'), open, 'plot');
    img.replaceWith(trigger);
    trigger.prepend(img);
  }
}

function download(name, url) {
  const link = element('a');
  link.download = name;
  link.href = url;
  link.click();
}

function viewMedia(img, source, svg) {
  const box = dialog(img.alt, 'viewer');
  const controls = element('div', 'viewer-controls');
  const stage = element('div', 'stage');
  const picture = img.cloneNode();
  picture.draggable = false;
  stage.append(picture);
  box.append(controls, stage);
  const size = svg?.match(/viewBox="([^"]+)"/)?.[1].split(/\s+/).map(Number);
  let width = size?.[2] || img.naturalWidth;
  let height = size?.[3] || img.naturalHeight;
  let after;
  let scale, x, y;
  function paint() {
    for (const layer of [picture, after]) {
      if (!layer) continue;
      layer.width = width;
      layer.height = height;
      layer.style.transform = 'translate(' + x + 'px,' + y + 'px) scale(' + scale + ')';
    }
    actual.textContent = Math.round(scale * 100) + '%';
  }
  function center(value) {
    scale = value;
    x = (stage.clientWidth - width * scale) / 2;
    y = (stage.clientHeight - height * scale) / 2;
    paint();
  }
  function fit() {
    if (width && height && stage.clientHeight > 32)
      center(Math.min((stage.clientWidth - 32) / width, (stage.clientHeight - 32) / height));
  }
  function zoom(factor, cx = stage.clientWidth/2, cy = stage.clientHeight/2) {
    if (scale * factor > 32 || scale * factor < .01) return;
    x = cx + (x - cx) * factor;
    y = cy + (y - cy) * factor;
    scale *= factor;
    paint();
  }
  stage.onwheel = e => {
    e.preventDefault();
    const rect = stage.getBoundingClientRect();
    zoom(e.deltaY < 0 ? 1.15 : 1/1.15, e.clientX - rect.left, e.clientY - rect.top);
  };
  let dx, dy;
  stage.onpointerdown = e => {
    stage.setPointerCapture(e.pointerId);
    dx = e.clientX - x;
    dy = e.clientY - y;
  };
  stage.onpointermove = e => {
    if (!stage.hasPointerCapture(e.pointerId)) return;
    x = e.clientX - dx;
    y = e.clientY - dy;
    paint();
  };
  const actual = button(tr('Масштаб 100%', 'Actual size'), '100%', () => center(1));
  const fitLabel = tr('Вписать', 'Fit');
  const group = element('div','zoom');
  group.append(button(tr('Уменьшить','Zoom out'), '−', () => zoom(.8)), actual,
    button(tr('Увеличить','Zoom in'), '+', () => zoom(1.25)), button(fitLabel, fitLabel, fit));
  controls.append(group);
  if (source) {
    const code = element('pre', 'source', source);
    code.hidden = true;
    box.append(code);
    const sourceLabel = tr('Исходник', 'Source');
    const toggle = button(sourceLabel, sourceLabel, () => {
      code.hidden = !code.hidden;
      stage.hidden = !code.hidden;
      toggle.setAttribute('aria-pressed', String(!code.hidden));
      controls.querySelectorAll('.zoom button').forEach(btn => btn.disabled = stage.hidden);
      if (!stage.hidden) fit();
    });
    const png = button(tr('Скачать PNG','Download PNG'), 'PNG', () => {
      // Ограничиваем память холста для широких схем. Для SVG размер не меняется.
      const ratio = Math.min(2, 4096 / Math.max(width, height));
      const canvas = element('canvas');
      canvas.width = Math.max(1, Math.round(width * ratio));
      canvas.height = Math.max(1, Math.round(height * ratio));
      const ctx = canvas.getContext('2d');
      ctx.fillStyle = getComputedStyle(stage).backgroundColor;
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
      download('diagram.png', canvas.toDataURL());
    });
    controls.append(toggle, button(tr('Скачать SVG','Download SVG'), 'SVG',
      () => download('diagram.svg', img.src)), png);
  } else {
    const label = item => item.parentElement.closest('.illustration').querySelector('.caption')?.textContent
      || item.alt || tr('Иллюстрация', 'Illustration');
    let index = gallery.indexOf(img);
    const title = box.querySelector('strong');
    const updateTitle = () => {
      title.textContent = (index + 1) + ' / ' + gallery.length + ' · ' + label(gallery[index]);
      box.setAttribute('aria-label', title.textContent);
    };
    updateTitle();
    if (gallery.length > 1) {
      const choice = element('select');
      choice.setAttribute('aria-label', tr('Вторая иллюстрация', 'Second image'));
      const clip = element('div', 'comparison');
      after = new Image();
      after.draggable = false;
      clip.append(after);
      const slider = element('input');
      slider.type = 'range';
      slider.setAttribute('aria-label', tr('До и после', 'Before and after'));
      slider.oninput = () => stage.style.setProperty('--split', slider.value + '%');
      stage.append(clip);
      box.append(slider);
      choice.onchange = () => {
        const other = gallery[Number(choice.value)];
        after.src = other.src;
        after.alt = label(other);
      };
      const compareTitle = tr('Сравнить', 'Compare');
      const compare = button(compareTitle, compareTitle, () => comparison(choice.hidden));
      function comparison(on) {
        choice.hidden = clip.hidden = slider.hidden = !on;
        compare.setAttribute('aria-pressed', String(on));
        if (!on) return;
        choice.replaceChildren();
        gallery.forEach((item, i) => {
          if (i !== index) choice.add(new Option((i+1) + ' · ' + label(item), String(i)));
        });
        choice.value = String((index + 1) % gallery.length);
        choice.onchange();
        slider.value = 50;
        slider.oninput();
      }
      comparison(false);
      function move(step) {
        comparison(false);
        index = (index + step + gallery.length) % gallery.length;
        const item = gallery[index];
        picture.src = item.src;
        picture.alt = item.alt;
        width = item.naturalWidth;
        height = item.naturalHeight;
        updateTitle();
        fit();
      }
      const prev = button(tr('Предыдущее изображение', 'Previous image'), '‹', () => move(-1));
      const next = button(tr('Следующее изображение', 'Next image'), '›', () => move(1));
      controls.prepend(prev, next);
      controls.append(compare, choice);
      box.onkeydown = e => {
        if (e.target.matches('input,select')) return;
        if (e.key === 'ArrowLeft') move(-1);
        if (e.key === 'ArrowRight') move(1);
      };
    }
  }
  box.onclose = () => box.remove();
  box.showModal();
  fit();
  const observer = new ResizeObserver(() => { if (!stage.hidden) fit(); });
  observer.observe(stage);
  box.addEventListener('close', () => observer.disconnect());
}
