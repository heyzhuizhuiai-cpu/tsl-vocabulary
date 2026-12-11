(() => {
  const STORAGE_KEY = 'tsl-vocabulary-review-v1';
  const PLAYER_KEY = 'tsl-player-prefs-v1';
  const statusText = { review: '待複習', learned: '已熟悉' };

  /* ---------- 本機複習紀錄（詳細頁、搜尋結果、練習共用） ---------- */
  const ReviewStore = {
    read() {
      try {
        const parsed = JSON.parse(localStorage.getItem(STORAGE_KEY) || '[]');
        return Array.isArray(parsed) ? parsed.filter((item) => item && item.id) : [];
      } catch (_) {
        return [];
      }
    },
    write(records) {
      try {
        localStorage.setItem(STORAGE_KEY, JSON.stringify(records));
        return true;
      } catch (_) {
        window.alert('無法儲存本機複習紀錄，請檢查瀏覽器儲存空間或隱私設定。');
        return false;
      }
    },
    get(id) {
      return this.read().find((item) => item.id === id) || null;
    },
    set(id, word, status) {
      const next = this.read().filter((item) => item.id !== id);
      next.unshift({ id, word, status, updatedAt: new Date().toISOString() });
      return this.write(next);
    },
    remove(id) {
      return this.write(this.read().filter((item) => item.id !== id));
    },
  };
  window.TSLReview = ReviewStore;

  function syncReviewButtons() {
    const records = new Map(ReviewStore.read().map((item) => [item.id, item.status]));
    document.querySelectorAll('[data-review-id]').forEach((button) => {
      const active = records.get(button.dataset.reviewId) === button.dataset.reviewStatus;
      button.setAttribute('aria-pressed', String(active));
      button.classList.toggle('is-active', active);
      button.textContent = active ? button.dataset.activeLabel : button.dataset.label;
      button.title = active ? '再按一次可取消' : '';
    });
  }

  /* 首頁第二顆按鈕：有待複習的詞時改成「繼續複習」 */
  function updateHeroNextStep(records) {
    const button = document.getElementById('hero-next-step');
    if (!button) return;
    if (!button.dataset.startHref) {
      button.dataset.startHref = button.getAttribute('href');
      button.dataset.startLabel = button.textContent.trim();
    }
    const pending = records.filter((item) => item.status === 'review').length;
    button.classList.toggle('has-review', pending > 0);
    button.setAttribute('href', pending ? button.dataset.reviewHref : button.dataset.startHref);
    button.textContent = pending ? `繼續複習（${pending} 個待複習）` : button.dataset.startLabel;
  }

  function renderRecords() {
    const list = document.getElementById('review-list');
    const quizLink = document.getElementById('review-quiz-link');
    const records = ReviewStore.read();
    if (quizLink) quizLink.hidden = !records.some((item) => item.status === 'review');
    updateHeroNextStep(records);
    if (!list) return;
    list.replaceChildren();
    if (!records.length) {
      const empty = document.createElement('p');
      empty.className = 'review-empty';
      empty.textContent = '尚無紀錄。在詞彙頁按「加入複習」，或在練習中答錯的詞，都會出現在這裡。';
      list.append(empty);
      return;
    }
    records.forEach((record) => {
      const row = document.createElement('div');
      row.className = 'review-row';
      const link = document.createElement('a');
      link.href = `/vocabulary/${encodeURIComponent(record.id)}`;
      link.textContent = record.word;
      const status = document.createElement('span');
      status.className = `review-status status-${record.status === 'learned' ? 'learned' : 'review'}`;
      status.textContent = statusText[record.status] || statusText.review;
      const remove = document.createElement('button');
      remove.type = 'button';
      remove.className = 'remove-review';
      remove.textContent = '移除';
      remove.setAttribute('aria-label', `把「${record.word}」從複習紀錄移除`);
      remove.addEventListener('click', () => {
        if (ReviewStore.remove(record.id)) refreshReviewUI();
      });
      row.append(link, status, remove);
      list.append(row);
    });
  }

  function refreshReviewUI() {
    syncReviewButtons();
    renderRecords();
  }
  window.TSLRefreshReview = refreshReviewUI;

  document.addEventListener('click', (event) => {
    const button = event.target.closest('[data-review-id]');
    if (!button) return;
    const { reviewId, reviewWord, reviewStatus } = button.dataset;
    const current = ReviewStore.get(reviewId);
    // 再按一次同一個狀態 = 取消；按另一個狀態 = 切換（兩者互斥）。
    const ok = current && current.status === reviewStatus
      ? ReviewStore.remove(reviewId)
      : ReviewStore.set(reviewId, reviewWord, reviewStatus);
    if (ok) refreshReviewUI();
  });

  // 其他分頁修改紀錄時同步更新。
  window.addEventListener('storage', (event) => {
    if (event.key === STORAGE_KEY) refreshReviewUI();
  });
  // 從上一頁返回（bfcache）時也重新讀取狀態。
  window.addEventListener('pageshow', refreshReviewUI);

  /* ---------- 影片、圖片載入失敗提示 ---------- */
  function showVideoError(video) {
    let fallback = video.parentElement.querySelector('.media-error');
    if (!fallback) {
      fallback = document.createElement('div');
      fallback.className = 'media-error';
      fallback.setAttribute('role', 'alert');
      const message = document.createElement('p');
      message.textContent = '影片載入失敗，請檢查網路後重試。';
      const retry = document.createElement('button');
      retry.type = 'button';
      retry.textContent = '重新載入影片';
      retry.addEventListener('click', () => {
        fallback.hidden = true;
        video.load();
        video.play().catch(() => {});
      });
      fallback.append(message, retry);
      video.insertAdjacentElement('afterend', fallback);
    }
    fallback.hidden = false;
  }

  function watchVideoErrors(video) {
    if (video.dataset.errorWatched) return;
    video.dataset.errorWatched = 'true';
    // 使用 <source> 時，載入失敗的事件發生在最後一個 <source> 上，而不是 <video>。
    const sources = video.querySelectorAll('source');
    if (sources.length) sources[sources.length - 1].addEventListener('error', () => showVideoError(video));
    video.addEventListener('error', () => showVideoError(video));
  }

  function watchImageErrors(image) {
    if (image.dataset.errorWatched) return;
    image.dataset.errorWatched = 'true';
    const fail = () => {
      const fallback = document.createElement('p');
      fallback.className = 'media-error';
      fallback.textContent = '圖片載入失敗，請稍後重試。';
      image.insertAdjacentElement('afterend', fallback);
      image.hidden = true;
    };
    if (image.complete && image.naturalWidth === 0 && image.currentSrc) fail();
    else image.addEventListener('error', fail, { once: true });
  }

  window.TSLMedia = { watchVideoErrors, watchImageErrors };
  document.querySelectorAll('video').forEach(watchVideoErrors);
  document.querySelectorAll('img').forEach(watchImageErrors);

  /* ---------- 學習用播放控制：慢放、重播、循環、鏡像 ---------- */
  function readPrefs() {
    try {
      const prefs = JSON.parse(localStorage.getItem(PLAYER_KEY) || '{}');
      return { speed: Number(prefs.speed) || 1, loop: Boolean(prefs.loop), mirror: Boolean(prefs.mirror) };
    } catch (_) {
      return { speed: 1, loop: false, mirror: false };
    }
  }

  function savePrefs(prefs) {
    try { localStorage.setItem(PLAYER_KEY, JSON.stringify(prefs)); } catch (_) { /* 偏好設定非必要 */ }
  }

  /* ---------- 畫布播放 ----------
     影片直接顯示時，Chrome 會在「硬體疊加層」與「一般合成」兩種繪製方式之間切換，
     兩者的換色結果不同，畫面會不定時閃一格偏色。改成：影片在背後解碼（看不見），
     每一格由網頁畫到 <canvas> 上，顏色永遠走同一條路徑，不會再閃。 */
  function paintOnCanvas(video) {
    if (video.dataset.canvas) return;
    const canvas = document.createElement('canvas');
    const context = canvas.getContext('2d', { alpha: false });
    if (!context) return;  // 不支援畫布時維持直接播放影片
    video.dataset.canvas = 'true';
    canvas.className = 'video-canvas';
    canvas.setAttribute('aria-hidden', 'true');
    video.insertAdjacentElement('afterend', canvas);
    video.classList.add('is-behind-canvas');
    const draw = () => {
      if (video.readyState < 2 || !video.videoWidth) return;
      if (canvas.width !== video.videoWidth || canvas.height !== video.videoHeight) {
        canvas.width = video.videoWidth;
        canvas.height = video.videoHeight;
      }
      context.drawImage(video, 0, 0, canvas.width, canvas.height);
    };
    if ('requestVideoFrameCallback' in HTMLVideoElement.prototype) {
      const onFrame = () => { draw(); video.requestVideoFrameCallback(onFrame); };
      video.requestVideoFrameCallback(onFrame);  // 影片每出一格就畫一格
    } else {
      const loop = () => { draw(); if (!video.paused && !video.ended) requestAnimationFrame(loop); };
      video.addEventListener('play', () => requestAnimationFrame(loop));
    }
    // 暫停、拖動、剛載入時也要畫出當下那一格
    ['loadeddata', 'seeked', 'pause'].forEach((name) => video.addEventListener(name, draw));
    // 點畫布等於點影片（播放／暫停）
    canvas.addEventListener('click', () => video.click());
    // 影片載入失敗時收起畫布，讓錯誤提示可見
    const hide = () => { canvas.hidden = true; video.classList.remove('is-behind-canvas'); };
    video.addEventListener('error', hide);
    video.querySelector('source:last-of-type')?.addEventListener('error', hide);
    draw();
  }

  function attachPlayer(video, tools) {
    if (!video || !tools) return;
    paintOnCanvas(video);
    const prefs = readPrefs();
    /* 影片開頭約 1.6 秒示範者還沒出現、結尾會淡出（見 video_timing.json）。
       只播放示範者在畫面上的區段，循環和重播都回到 start，避免示範者消失又出現造成閃爍。 */
    const start = Number(video.dataset.start) || 0;
    const end = Number(video.dataset.end) || 0;
    const shouldLoop = () => prefs.loop || video.dataset.autoloop === 'true';
    const toStart = () => { if (Math.abs(video.currentTime - start) > 0.03) video.currentTime = start; };
    const finish = () => {
      if (shouldLoop()) {
        toStart();
        video.play().catch(() => {});
      } else {
        video.pause();
      }
    };
    const pastEnd = () => end && video.currentTime >= end - 0.02;
    const watchFrames = () => {
      if (!video.paused && pastEnd()) finish();
      video.requestVideoFrameCallback(watchFrames);
    };
    if (end && 'requestVideoFrameCallback' in HTMLVideoElement.prototype) {
      video.requestVideoFrameCallback(watchFrames);  // 每一格都檢查，準確停在淡出前
    } else if (end) {
      video.addEventListener('timeupdate', () => { if (!video.paused && pastEnd()) finish(); });
    }
    video.addEventListener('ended', finish);
    video.addEventListener('play', () => {
      if (video.currentTime < start - 0.05 || pastEnd()) toStart();
    });
    video.addEventListener('seeked', () => {
      if (video.currentTime < start - 0.05) toStart();
    });
    video.addEventListener('loadedmetadata', () => {
      if (video.currentTime < start - 0.05) toStart();
    });
    const apply = () => {
      video.playbackRate = prefs.speed;
      video.defaultPlaybackRate = prefs.speed;
      video.loop = false;  // 由上面的 finish() 處理循環，才能回到 start 而不是 0
      video.classList.toggle('is-mirrored', prefs.mirror);
      video.nextElementSibling?.classList.toggle('is-mirrored', prefs.mirror && video.nextElementSibling.matches('.video-canvas'));
      /* 不用瀏覽器內建控制列：它會在影片下半部蓋一層深色漸層，
         每次循環跳回開頭、暫停或拖動時又自動出現，畫面看起來突然變暗再變亮。
         改用下方的播放鍵、進度條，以及點擊畫面播放／暫停。 */
      video.controls = false;
      tools.querySelectorAll('[data-speed]').forEach((button) => {
        const active = Number(button.dataset.speed) === prefs.speed;
        button.classList.toggle('is-active', active);
        button.setAttribute('aria-pressed', String(active));
      });
      tools.querySelectorAll('[data-action="loop"]').forEach((button) => {
        button.classList.toggle('is-active', prefs.loop);
        button.setAttribute('aria-pressed', String(prefs.loop));
      });
      tools.querySelectorAll('[data-action="mirror"]').forEach((button) => {
        button.classList.toggle('is-active', prefs.mirror);
        button.setAttribute('aria-pressed', String(prefs.mirror));
      });
    };
    tools.addEventListener('click', (event) => {
      const button = event.target.closest('button');
      if (!button) return;
      if (button.dataset.action === 'play') {
        if (video.paused) video.play().catch(() => {});
        else video.pause();
        return;
      }
      if (button.dataset.speed) {
        prefs.speed = Number(button.dataset.speed);
        if (video.paused) video.play().catch(() => {});
      } else if (button.dataset.action === 'replay') {
        video.currentTime = start;
        video.play().catch(() => {});
      } else if (button.dataset.action === 'loop') {
        prefs.loop = !prefs.loop;
      } else if (button.dataset.action === 'mirror') {
        prefs.mirror = !prefs.mirror;
      }
      savePrefs(prefs);
      apply();
    });
    const syncPlay = () => {
      tools.querySelectorAll('[data-action="play"]').forEach((button) => {
        button.textContent = video.paused ? '▶ 播放' : '❚❚ 暫停';
      });
    };
    video.addEventListener('play', syncPlay);
    video.addEventListener('pause', syncPlay);
    video.addEventListener('click', () => {
      if (video.paused) video.play().catch(() => {});
      else video.pause();
    });
    if (!video.hasAttribute('data-daily-video')) addProgress(video, tools, start, () => end || video.duration || 0);
    // 部分瀏覽器載入影片後會把速度重設為 1，載入完成再套用一次。
    video.addEventListener('loadedmetadata', apply);
    apply();
    syncPlay();
  }
  /* 進度條：放在影片下方（不蓋在畫面上），範圍是示範者在畫面上的那一段 */
  function addProgress(video, tools, start, getEnd) {
    const bar = document.createElement('div');
    bar.className = 'player-progress';
    bar.innerHTML = '<input type="range" min="0" max="1" step="0.01" value="0" aria-label="播放進度">'
      + '<span class="progress-time" aria-hidden="true">0.0 / 0.0 秒</span>';
    tools.parentNode.insertBefore(bar, tools);
    const range = bar.querySelector('input');
    const label = bar.querySelector('.progress-time');
    let dragging = false;
    const render = () => {
      const end = getEnd();
      if (!end) return;
      const length = Math.max(end - start, 0.1);
      const at = Math.min(Math.max(video.currentTime - start, 0), length);
      range.max = length.toFixed(2);
      if (!dragging) range.value = at.toFixed(2);
      range.style.setProperty('--progress', `${(at / length) * 100}%`);
      label.textContent = `${at.toFixed(1)} / ${length.toFixed(1)} 秒`;
    };
    const tick = () => {
      render();
      if (!video.paused) requestAnimationFrame(tick);
    };
    video.addEventListener('play', () => requestAnimationFrame(tick));
    ['loadedmetadata', 'seeked', 'pause', 'timeupdate'].forEach((name) => video.addEventListener(name, render));
    range.addEventListener('input', () => {
      dragging = true;
      video.currentTime = start + Number(range.value);
      render();
    });
    range.addEventListener('change', () => { dragging = false; render(); });
    render();
  }
  window.TSLPlayer = { attach: attachPlayer };

  document.querySelectorAll('[data-learning-video]').forEach((video) => {
    attachPlayer(video, video.closest('.player')?.querySelector('[data-player-tools]'));
  });

  /* 首頁「今日一詞」：靜音自動循環播放；使用者設定「減少動態效果」時不自動播放 */
  const dailyVideo = document.querySelector('[data-daily-video]');
  if (dailyVideo) {
    const calm = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (!calm) {
      dailyVideo.dataset.autoloop = 'true';  // 由播放器從示範者出現的地方重新開始
      dailyVideo.play().catch(() => {});
    }
  }

  /* ---------- 冊別 / 單元下拉選單連動 ---------- */
  const book = document.getElementById('book');
  const unit = document.getElementById('unit');
  if (book && unit) {
    const filterUnits = () => {
      const selected = book.value;
      unit.querySelectorAll('optgroup').forEach((group) => {
        const hide = Boolean(selected) && group.dataset.book !== selected;
        group.hidden = hide;
        group.disabled = hide;
      });
      if (unit.selectedOptions[0]?.parentElement?.disabled) unit.value = '';
    };
    book.addEventListener('change', filterUnits);
    unit.addEventListener('change', () => {
      const option = unit.selectedOptions[0];
      if (option?.dataset.book && book.value !== option.dataset.book) book.value = option.dataset.book;
    });
    filterUnits();
  }

  refreshReviewUI();
})();
