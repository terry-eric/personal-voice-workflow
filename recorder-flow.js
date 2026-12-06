(() => {
  if (!localVoiceService) return;
  const tip = document.getElementById('recordTip');
  tip.insertAdjacentHTML('beforebegin', `
    <section id="recordingFlow" aria-label="錄完後的下一步">
      <h3>錄完後的下一步</h3>
      <p id="recordStep" role="status">錄完按「停止並接受」，就會出現儲存按鈕。</p>
      <div class="record-flow-actions">
        <button class="primary" id="saveVoiceTake" type="button" hidden>儲存這次錄音</button>
        <button id="resumeVoiceTake" type="button" hidden>繼續上次的錄音</button>
        <button id="importVoiceTake" type="button">匯入已下載的連續錄音</button>
        <input id="importVoiceFiles" type="file" accept=".wav,.json" multiple hidden>
        <button id="openVoiceTake" type="button" hidden>開啟錄音資料夾</button>
      </div>
      <div id="reviewVoiceTake" hidden></div>
      <textarea id="localVoicePrompt" aria-label="續訓指令" rows="4" readonly hidden></textarea>
    </section>`);
  const find = id => document.getElementById(id);
  const note = find('recordStep');
  const save = find('saveVoiceTake');
  const resume = find('resumeVoiceTake');
  const review = find('reviewVoiceTake');
  const open = find('openVoiceTake');
  const download = find('downloadTakes');
  download.textContent = '另存音檔';
  const homeResume = document.createElement('button');
  homeResume.type = 'button';
  homeResume.className = 'guide-confirm';
  homeResume.hidden = true;
  homeResume.textContent = '繼續核對上次錄音';
  find('sidebarDataReadinessHost').append(homeResume);
  let saved, latest, pending, busy = false;
  let savedAudio = new WeakSet();
  let reviewDraftUnsaved = false;

  async function request(path, payload, project = activeVoiceProject) {
    const options = payload === undefined ? {cache:'no-store'} : {
      method:'POST', headers:{'X-Voice-Workflow':'recording'}, body:payload
    };
    if (typeof payload === 'string') options.headers['Content-Type'] = 'application/json';
    const response = await fetch(voiceProjectUrl(path, project), options);
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || '本機錄音服務目前無法使用。錄音還在這個分頁，可先另存音檔。');
    return data.recording;
  }

  function currentTake() {
    if (recordingPending || mediaRecorder?.state === 'recording') return null;
    if (recordMode === 'continuous' && continuousWav) {
      return {mode:'continuous', files:[continuousWav], rows:continuousSegments.map((text, index) => ({
        text, end_seconds:continuousMarks[index] ? Number((continuousMarks[index].at/1000).toFixed(3)) : null
      }))};
    }
    if (recordMode !== 'line' || !completedTakes.size) return null;
    const takes = [...completedTakes.entries()].sort(([a],[b]) => a-b);
    return {mode:'line', files:takes.map(([,wav]) => wav), rows:takes.map(([index]) => ({text:recordingLines[index]}))};
  }

  function sameFiles(left, right) {
    return left.length===right.length && left.every((file,index) => file===right[index]);
  }

  function updateButtons() {
    const take = currentTake();
    const available = take && take.files.some(file => !savedAudio.has(file));
    save.hidden = !available;
    save.disabled = busy;
    resume.hidden = !latest || saved?.id===latest.id || mediaRecorder?.state==='recording';
    homeResume.hidden = !latest || Boolean(latest.training_path);
    if (available && !busy) note.textContent = '已完成錄音。下一步按「儲存這次錄音」。';
  }

  async function storeTake(take) {
    if (busy) return;
    if (!pending || !sameFiles(take.files,pending.files)) {
      pending = {id:crypto.randomUUID().replaceAll('-',''), files:take.files};
    }
    const payload = new FormData();
    payload.append('metadata',JSON.stringify({id:pending.id,mode:take.mode,rows:take.rows}));
    for (const blob of take.files) payload.append('audio',blob,'take.wav');
    busy = true;
    save.disabled = true;
    note.textContent = '正在儲存錄音…';
    try {
      const recording = await request('/api/recordings',payload);
      take.files.forEach(file => savedAudio.add(file));
      latest = recording;
      renderReview(recording);
    } catch (error) {
      note.textContent = error.message;
    } finally {
      busy = false;
      save.disabled = false;
      if (saved && take.files.every(file => savedAudio.has(file))) updateButtons();
    }
  }

  function player(recording,index) {
    const media = document.createElement('audio');
    media.controls = true;
    media.preload = 'metadata';
    media.src = voiceProjectUrl(`/api/recordings/${recording.id}/audio/${index}.wav`);
    return media;
  }

  function renderReview(recording) {
    saved = recording;
    reviewDraftUnsaved = false;
    const reviewKey = `voice-review:${activeVoiceProject}:${recording.id}`;
    open.hidden = false;
    review.hidden = false;
    review.replaceChildren();
    find('localVoicePrompt').hidden = true;

    if (recording.training_path) {
      note.textContent = '本專案的訓練音檔與 manifest.jsonl 已儲存。';
      const copy = document.createElement('button');
      copy.type = 'button';
      copy.className = 'primary';
      copy.textContent = activeVoiceProject === 'default' ? '複製續訓指令' : '複製訓練指令';
      copy.onclick = async () => {
        const prompt = activeVoiceProject === 'default'
          ? `請用 ${recording.training_path} 的新錄音，和原訓練資料合併，從我現有的 VoxCPM 1.5 LoRA 檢查點繼續。先確認清單、音檔和逐字稿通過驗證，再試跑 2 步。保留原有檢查點。`
          : `請驗證「${activeVoiceProjectName}」的 ${recording.training_path} 裡的訓練清單、音檔和逐字稿。只使用這個專案的資料。若要從既有模型續訓，請先確認指定的檢查點。`;
        try {
          await navigator.clipboard.writeText(prompt);
          note.textContent = '已複製訓練指令，可貼給 Codex。';
        } catch {
          const manual = find('localVoicePrompt');
          manual.value = prompt;
          manual.hidden = false;
          manual.focus();
          manual.select();
          note.textContent = '請按 Ctrl+C 複製已選取的訓練指令。';
        }
      };
      review.append(copy);
      return;
    }

    note.textContent = '錄音已儲存。下一步是試聽並核對逐字稿。';
    let restored = [];
    try {
      const storedRows = JSON.parse(localStorage.getItem(reviewKey) || '[]');
      if (Array.isArray(storedRows)) restored = storedRows;
    } catch {}
    const continuous = recording.mode==='continuous';
    const sharedPlayer = continuous ? player(recording,1) : null;
    if (sharedPlayer) {
      review.append(sharedPlayer);
      review.insertAdjacentHTML('beforeend','<p>結束秒數空白時，播放到那段念完的位置，再按「用播放位置」。</p>');
    }
    const rows = recording.rows.map((recorded,index) => {
      const panel = document.createElement('fieldset');
      panel.innerHTML = '<legend></legend><label>逐字稿<textarea rows="2"></textarea></label><label><input type="checkbox" checked> 收錄到訓練資料</label>';
      panel.querySelector('legend').textContent = `第 ${index+1} 段`;
      const text = panel.querySelector('textarea');
      const include = panel.querySelector('input');
      text.value = restored[index]?.text ?? recorded.text;
      include.checked = restored[index]?.include ?? true;
      let end;
      if (continuous) {
        panel.insertAdjacentHTML('afterbegin','<label>結束秒數 <input type="number" min="0.01" step="0.001"><button type="button">用播放位置</button></label>');
        end = panel.querySelector('input[type=number]');
        const duration = recording.audio[0].seconds;
        end.max = duration;
        const rememberedEnd = restored[index]?.end_seconds ?? recorded.end_seconds;
        if (rememberedEnd > 0 && rememberedEnd <= duration) end.value = rememberedEnd;
        panel.querySelector('button').onclick = () => {
          end.value = Math.min(Math.round(sharedPlayer.currentTime*1000),Math.floor(duration*1000))/1000;
          end.dispatchEvent(new Event('input',{bubbles:true}));
        };
      } else {
        panel.append(player(recording,index+1));
      }
      review.append(panel);
      return {text,include,end};
    });
    review.insertAdjacentHTML('beforeend','<label><input id="voiceReviewConfirmed" type="checkbox"> 我已試聽，文稿和時間都對得上</label><div class="record-flow-actions"><button id="prepareVoiceTake" class="primary" type="button" disabled>整理成訓練資料</button></div>');
    const checked = find('voiceReviewConfirmed');
    const prepare = find('prepareVoiceTake');
    const reviewRows = () => rows.map(row => ({
      text:row.text.value, include:row.include.checked, end_seconds:row.end?.value ? Number(row.end.value) : null
    }));
    review.oninput = event => {
      if (event.target !== checked) {
        checked.checked = false;
        try {
          localStorage.setItem(reviewKey, JSON.stringify(reviewRows()));
          reviewDraftUnsaved = false;
        } catch {
          reviewDraftUnsaved = true;
          note.textContent = '核對修改尚未儲存。整理成訓練資料後即可切換專案。';
        }
      }
      prepare.disabled = !checked.checked;
    };
    prepare.onclick = async () => {
      if (busy) return;
      busy = true;
      prepare.disabled = true;
      note.textContent = '正在切段、轉成 44.1 kHz WAV，並建立訓練清單…';
      try {
        const payload = {confirmed:checked.checked,rows:reviewRows()};
        const ready = await request(`/api/recordings/${recording.id}/prepare`,JSON.stringify(payload));
        try { localStorage.removeItem(reviewKey); } catch {}
        latest = ready;
        renderReview(ready);
        updateButtons();
        refreshTrainingStatus();
      } catch (error) {
        note.textContent = error.message;
        prepare.disabled = false;
      } finally {
        busy = false;
        updateButtons();
      }
    };
  }

  save.onclick = () => { const take=currentTake(); if (take) storeTake(take); };
  resume.onclick = () => { if (latest) { renderReview(latest); updateButtons(); } };
  homeResume.onclick = () => {
    if (!latest) return;
    find('openRecorder').click();
    renderReview(latest);
    updateButtons();
  };
  open.onclick = async () => {
    try { await request(`/api/recordings/${saved.id}/open`,'{}'); }
    catch (error) { note.textContent = error.message; }
  };
  const picker = find('importVoiceFiles');
  find('importVoiceTake').onclick = () => picker.click();
  picker.onchange = async () => {
    const project = activeVoiceProject;
    try {
      const files = [...picker.files];
      const wav = files.find(file => /\.wav$/i.test(file.name));
      const meta = files.find(file => /\.json$/i.test(file.name));
      if (files.length !== 2 || !wav || !meta) throw new Error('請一起選擇這次錄音的 WAV 和段落 JSON。');
      const data = JSON.parse(await meta.text());
      if (project !== activeVoiceProject) throw new Error('已切換專案，請重新選取要匯入的錄音。');
      if (!Array.isArray(data.checkpoints) || !data.checkpoints.length) throw new Error('這份 JSON 找不到錄音段落。');
      await storeTake({mode:'continuous',files:[wav],rows:data.checkpoints});
    } catch (error) { note.textContent = error.message; }
    finally { picker.value = ''; }
  };
  new MutationObserver(updateButtons).observe(download,{attributes:true,attributeFilter:['disabled']});
  new MutationObserver(updateButtons).observe(find('startTake'),{attributes:true,attributeFilter:['disabled']});
  document.addEventListener('voice-recording-changed', updateButtons);
  async function loadLatest() {
    const project = activeVoiceProject;
    try {
      const result = await request('/api/recording-latest', undefined, project);
      if (project === activeVoiceProject) { latest = result; updateButtons(); }
    } catch {}
  }
  document.addEventListener('voice-project-before-change', event => {
    const unsaved = (continuousWav && !savedAudio.has(continuousWav)) ||
      [...completedTakes.values()].some(file => !savedAudio.has(file));
    if (recordingPending || mediaRecorder?.state === 'recording') {
      event.detail.message = '請先停止並接受錄音，再儲存後切換專案。';
    } else if (busy) {
      event.detail.message = '錄音仍在儲存或整理，請稍等再切換專案。';
    } else if (unsaved || reviewDraftUnsaved) {
      event.detail.message = '請先回錄音室儲存這次錄音或核對結果，再切換專案。';
    }
    if (event.detail.message) event.preventDefault();
  });
  document.addEventListener('voice-project-changed', () => {
    saved = latest = pending = undefined;
    savedAudio = new WeakSet();
    reviewDraftUnsaved = false;
    review.replaceChildren();
    review.hidden = open.hidden = find('localVoicePrompt').hidden = true;
    note.textContent = `目前專案是「${activeVoiceProjectName}」。錄完按「停止並接受」，就會出現儲存按鈕。`;
    updateButtons();
    loadLatest();
  });
  loadLatest();
  updateButtons();
})();
