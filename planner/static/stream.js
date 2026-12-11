// SPDX-License-Identifier: GPL-3.0-only
// Copyright © 2026 Sergei Labutin
// Additional terms under GPL-3.0 section 7: see NOTICE.md
// Общий поток событий программы для всех её окон — SharedWorker (разбор 2026-12-10).
// Каждое окно программы — главное и окна поверх игры — держало свой поток /api/events, а движок окна (Chromium)
// открывает к одному адресу не больше 6 соединений сразу. С шестым окном (счётчик опыта) потоки заняли все шесть,
// и любой другой запрос страницы — «Настройки», вкладки, нажатия — ждал без конца. Здесь поток один на адрес
// (свой у «Игры» и у «Крафта», язык — в адресе) для всех окон: окно присылает {on: адрес} и получает {data} или
// {error}; уходя — {off: адрес}. Новое окно получает свежее состояние: поток открывается заново, и первым сервер
// шлёт текущее — всем окнам этого адреса (то же состояние, свежие часы отправки).
'use strict';
const streams = new Map();      // адрес -> {es, ports}

// только поток событий самой программы: другие адреса окну здесь не открыть
const allowed = url => {
  try {
    const u = new URL(url);
    return u.origin === self.location.origin && u.pathname === '/api/events';
  } catch (err) {
    return false;
  }
};

function open(url, s) {
  if (s.es) s.es.close();
  const es = new EventSource(url);
  es.onmessage = e => { for (const p of s.ports) p.postMessage({data: e.data}); };
  es.onerror = () => { for (const p of s.ports) p.postMessage({error: true}); };
  s.es = es;
}

self.addEventListener('connect', e => {
  const port = e.ports[0];
  port.onmessage = m => {
    const d = m.data || {};
    if (typeof d.on === 'string' && allowed(d.on)) {
      let s = streams.get(d.on);
      if (!s) {
        s = {es: null, ports: new Set()};
        streams.set(d.on, s);
      }
      s.ports.add(port);
      open(d.on, s);
    } else if (typeof d.off === 'string') {
      const s = streams.get(d.off);
      if (!s) return;
      s.ports.delete(port);
      if (!s.ports.size) {
        s.es.close();
        streams.delete(d.off);
      }
    }
  };
  port.start();
});
