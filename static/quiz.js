(() => {
  /* 教材圖解：白底圖框，只顯示有內容的範圍並還原壓扁比例。
     crop 是伺服器算好的 CSS 變數（見 app.py 的 image_crop_style 與 image_bounds.json）。 */
  function textbookImage(url, alt, crop, boxClass) {
    const box = document.createElement('span');
    box.className = boxClass;
    const cropper = document.createElement('span');
    cropper.className = 'image-crop';
    if (crop) cropper.setAttribute('style', crop);
    const image = document.createElement('img');
    image.className = 'textbook-image';
    image.src = url;
    image.alt = alt;
    cropper.append(image);
    box.append(cropper);
    return { box, image };
  }
  const app = document.getElementById('quiz-app');
  const historyList = document.getElementById('quiz-history-list');
  const HISTORY_KEY = 'tsl-quiz-history-v1';
  const params = new URLSearchParams(window.location.search);
  const wantsReview = params.get('mode') === 'review';
  let quizId = null;
  let questions = [];
  let mode = 'daily';
  let current = 0;
  let busy = false;

  const el = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  };

  async function postJson(url, body = {}) {
    let response;
    try {
      response = await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
    } catch (_) {
      throw new Error('網路連線中斷，請確認網路後再試一次。');
    }
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.error || '連線發生問題，請稍後再試。');
    return payload;
  }

  function showMessage(message, actionText, action) {
    app.replaceChildren();
    const box = el('div', 'quiz-empty');
    box.append(el('p', '', message));
    if (actionText && action) {
      const button = el('button', 'quiz-primary', actionText);
      button.type = 'button';
      button.addEventListener('click', action);
      box.append(button);
    }
    app.append(box);
  }

  function reviewIds() {
    return (window.TSLReview?.read() || []).filter((item) => item.status === 'review').map((item) => item.id);
  }

  /* 題目影片：左上角字卡以模糊遮罩蓋住，作答後移除。 */
  function buildQuestionMedia(question) {
    const wrap = el('div', 'quiz-stage');
    const frame = el('div', 'quiz-frame');
    if (question.video_url) {
      const video = document.createElement('video');
      video.playsInline = true;
      video.muted = true;
      video.autoplay = true;
      video.preload = 'auto';
      video.setAttribute('aria-label', '本題手語示範影片');
      const source = document.createElement('source');
      source.src = `${question.video_url}#t=${question.video_start || 0}`;
      video.dataset.start = question.video_start || 0;
      if (question.video_end) video.dataset.end = question.video_end;
      source.type = 'video/mp4';
      video.append(source, '您的瀏覽器不支援影片播放。');
      frame.append(video);
      window.TSLMedia?.watchVideoErrors(video);
      const tools = el('div', 'player-tools compact');
      tools.innerHTML = '<div class="tool-group" role="group" aria-label="播放速度"><span class="tool-label">速度</span>'
        + '<button type="button" class="tool" data-speed="0.5">0.5×</button>'
        + '<button type="button" class="tool" data-speed="0.75">0.75×</button>'
        + '<button type="button" class="tool" data-speed="1">1×</button></div>'
        + '<div class="tool-group"><button type="button" class="tool" data-action="play">▶ 播放</button>'
        + '<button type="button" class="tool" data-action="replay">↺ 重播</button>'
        + '<button type="button" class="tool" data-action="mirror" aria-pressed="false">⇋ 鏡像</button></div>';
      wrap.append(frame, tools);
      window.TSLPlayer?.attach(video, tools);
    } else if (question.image_url) {
      const { box, image } = textbookImage(question.image_url, '本題手語圖解', question.image_crop, 'quiz-image-box');
      frame.append(box);
      window.TSLMedia?.watchImageErrors(image);
      wrap.append(frame);
    } else {
      frame.append(el('p', 'media-error', '此題的影片目前無法提供，請直接選擇或跳到下一次練習。'));
      wrap.append(frame);
    }
    const mask = el('div', 'caption-mask');
    mask.setAttribute('aria-hidden', 'true');
    mask.append(el('span', '', '答案已遮住'));
    frame.append(mask);
    return wrap;
  }

  function renderQuestion() {
    const question = questions[current];
    if (!question) return finishQuiz();
    busy = false;
    app.replaceChildren();
    const top = el('div', 'quiz-progress', `${mode === 'review' ? '複習練習 · ' : ''}第 ${current + 1} 題 / ${questions.length}`);
    const bar = el('div', 'quiz-progress-track');
    bar.setAttribute('role', 'progressbar');
    bar.setAttribute('aria-valuemin', '0');
    bar.setAttribute('aria-valuemax', String(questions.length));
    bar.setAttribute('aria-valuenow', String(current));
    const fill = el('span');
    fill.style.width = `${(current / questions.length) * 100}%`;
    bar.append(fill);
    const instruction = el('h2', 'quiz-instruction', '這個手語是什麼意思？');
    const hint = el('p', 'quiz-hint', '看不清楚可以按 0.5× 慢放或重播。');
    app.append(top, bar, instruction, hint, buildQuestionMedia(question));

    const options = el('div', 'quiz-options');
    options.setAttribute('role', 'group');
    options.setAttribute('aria-label', '選項');
    question.options.forEach((option, index) => {
      const button = el('button', 'quiz-option');
      button.type = 'button';
      button.dataset.optionId = option.id;
      button.append(el('span', 'option-key', String(index + 1)), document.createTextNode(option.word));
      button.addEventListener('click', () => submitAnswer(option.id));
      options.append(button);
    });
    app.append(options);
    options.querySelector('button')?.focus({ preventScroll: true });
  }

  async function submitAnswer(selectedId) {
    if (busy) return;
    busy = true;
    const buttons = app.querySelectorAll('.quiz-option');
    buttons.forEach((button) => { button.disabled = true; });
    try {
      const result = await postJson('/api/quiz/answer', { quiz_id: quizId, index: current, selected_id: selectedId });
      if (!result.correct) window.TSLReview?.set(result.correct_id, result.word, 'review');
      showFeedback(result);
    } catch (error) {
      busy = false;
      buttons.forEach((button) => { button.disabled = false; });
      const message = el('p', 'alert', error.message);
      message.setAttribute('role', 'alert');
      app.append(message);
    }
  }

  function showFeedback(result) {
    app.querySelector('.caption-mask')?.remove();
    app.querySelectorAll('.quiz-option').forEach((button) => {
      if (button.dataset.optionId === result.correct_id) button.classList.add('is-correct');
      else if (button.dataset.optionId === result.selected_id) button.classList.add('is-wrong');
    });
    const fill = app.querySelector('.quiz-progress-track span');
    if (fill) fill.style.width = `${((current + 1) / questions.length) * 100}%`;

    const panel = el('div', `quiz-feedback${result.correct ? '' : ' is-wrong'}`);
    panel.setAttribute('role', 'status');
    panel.append(el('h3', '', result.correct ? `答對了！這是「${result.word}」` : `正確答案是「${result.word}」`));
    if (!result.correct) panel.append(el('p', 'quiz-meta', '已自動加入你的複習紀錄。'));
    const body = el('div', 'feedback-body');
    if (result.image_url) {
      const { box } = textbookImage(result.image_url, `${result.word} 教材圖解`, result.image_crop, 'detail-image-box feedback-image-box');
      body.append(box);
    }
    const text = el('div');
    text.append(el('h4', '', '動作說明'), el('p', '', result.description || '教材未提供描述。'));
    const link = el('a', 'detail-link', '打開詞彙頁，用慢速再看一次 →');
    link.href = result.detail_url;
    link.target = '_blank';
    link.rel = 'noopener';
    text.append(link);
    body.append(text);
    panel.append(body);

    const next = el('button', 'quiz-primary', current + 1 < questions.length ? '下一題 →' : '看結果');
    next.type = 'button';
    next.addEventListener('click', () => {
      current += 1;
      if (current < questions.length) renderQuestion();
      else finishQuiz();
    });
    panel.append(next);
    app.append(panel);
    next.focus({ preventScroll: true });
    panel.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }

  async function finishQuiz() {
    showMessage('正在計算結果…');
    try {
      const result = await postJson('/api/quiz/finish', { quiz_id: quizId });
      const record = { date: new Date().toISOString(), score: result.score, total: result.total, mode };
      try {
        const old = JSON.parse(localStorage.getItem(HISTORY_KEY) || '[]');
        localStorage.setItem(HISTORY_KEY, JSON.stringify([record, ...(Array.isArray(old) ? old : [])].slice(0, 30)));
      } catch (_) { /* 瀏覽器無法儲存時，本次結果仍會顯示。 */ }
      renderResult(result);
      renderHistory();
    } catch (error) {
      showMessage(error.message, '重新開始練習', () => startQuiz());
    }
  }

  function renderResult(result) {
    app.replaceChildren();
    const panel = el('div', 'quiz-result');
    panel.append(el('p', 'eyebrow', '本次結果'));
    panel.append(el('h2', '', `答對 ${result.score} / ${result.total} 題`));
    panel.append(el('h3', '', result.pending_review.length ? '這些詞已加入複習紀錄' : '全部答對，做得好！'));
    if (result.pending_review.length) {
      const list = el('ul');
      result.pending_review.forEach((item) => {
        const li = el('li');
        const link = el('a', '', item.word);
        link.href = `/vocabulary/${encodeURIComponent(item.id)}`;
        li.append(link);
        list.append(li);
      });
      panel.append(list);
    }
    const actions = el('div', 'result-actions');
    // 這次有答錯時，把「練習待複習的詞」放在第一個並當成主要按鈕（2026-12-14 使用者測試 U6、U7）
    const reviewFirst = result.pending_review.length > 0 && reviewIds().length > 0;
    const again = el('button', reviewFirst ? 'quiz-secondary' : 'quiz-primary', '再練習一次');
    again.type = 'button';
    again.addEventListener('click', () => startQuiz(false));
    actions.append(again);
    if (reviewIds().length) {
      const review = el('button', reviewFirst ? 'quiz-primary' : 'quiz-secondary', '練習待複習的詞');
      review.type = 'button';
      review.addEventListener('click', () => startQuiz(true));
      if (reviewFirst) actions.prepend(review);
      else actions.append(review);
    }
    panel.append(actions);
    app.append(panel);
  }

  function renderHistory() {
    if (!historyList) return;
    let records = [];
    try { records = JSON.parse(localStorage.getItem(HISTORY_KEY) || '[]'); } catch (_) { records = []; }
    historyList.replaceChildren();
    if (!Array.isArray(records) || !records.length) {
      historyList.append(el('p', '', '完成一次練習後，紀錄會顯示在這裡。'));
      return;
    }
    records.slice(0, 5).forEach((record) => {
      const date = new Date(record.date).toLocaleDateString('zh-TW');
      const label = record.mode === 'review' ? '複習練習' : '每日練習';
      historyList.append(el('p', '', `${date}　${label}　答對 ${record.score} / ${record.total} 題`));
    });
  }

  async function startQuiz(useReview = wantsReview) {
    showMessage('正在準備練習…');
    current = 0;
    const ids = useReview ? reviewIds() : [];
    try {
      const result = await postJson('/api/quiz/start', ids.length ? { word_ids: ids } : {});
      quizId = result.quiz_id;
      questions = result.questions || [];
      mode = result.mode || 'daily';
      if (!questions.length) {
        showMessage('目前沒有可播放的教材影片，請稍後再試。', '返回首頁', () => { window.location.href = '/'; });
        return;
      }
      renderQuestion();
      if (useReview && !ids.length) {
        app.prepend(el('p', 'quiz-warning', '目前沒有待複習的詞，先進行每日練習。'));
      } else if (result.shortage) {
        app.prepend(el('p', 'quiz-warning', `這次有 ${questions.length} 題可以練習。`));
      }
    } catch (error) {
      showMessage(error.message, '重新載入題目', () => startQuiz(useReview));
    }
  }

  // 鍵盤 1–4 選答案、Enter 下一題。
  document.addEventListener('keydown', (event) => {
    if (event.target.matches('input, textarea, select')) return;
    const number = Number(event.key);
    if (number >= 1 && number <= 4) {
      const button = app.querySelectorAll('.quiz-option')[number - 1];
      if (button && !button.disabled) button.click();
    }
  });

  renderHistory();
  startQuiz();
})();
