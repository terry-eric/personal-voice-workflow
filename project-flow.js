(() => {
  if (!localVoiceService) return;
  const find = id => document.getElementById(id);
  const panel = find('voiceProjectPicker');
  const select = find('voiceProjectSelect');
  const form = find('voiceProjectForm');
  const nameField = find('voiceProjectName');
  const message = find('voiceProjectMessage');
  const newButton = find('newVoiceProject');
  const main = document.querySelector('main');
  const originalScenes = [...defaultScenes];
  const originalStatus = find('voiceProjectStatus').textContent;
  const originalTrainingStep = find('voiceProjectTrainingStep').textContent;
  const originalNodeSummaries = Object.entries(namedProjectNodes)
    .filter(([,node]) => node.summary)
    .map(([key,node]) => {
      const description = document.querySelector(`[data-node="${key}"] .node-desc`);
      return {description, original:description.textContent, summary:node.summary};
    });
  const blankDraft = {
    text:'先選擇情境與情緒，再按下「生成測試文稿」。',
    prompt:'生成後會顯示對應的情緒與節奏提示。',
    length_label:'約 30 秒', scene_label:'科普解說',
    scene:'科普解說', emotion:'自然敘述', length:'medium', custom_scenes:[],
    imported_transcript:'', segments:[],
  };
  let projects = [];
  let switching = false;
  let creationRequest;
  let queuedSave = Promise.resolve();
  const savedSnapshots = new Map();

  async function request(path, method = 'GET', data) {
    const options = {method, cache:'no-store'};
    if (data) {
      options.headers = {'Content-Type':'application/json', 'X-Voice-Workflow':'project'};
      options.body = JSON.stringify(data);
    }
    const response = await fetch(path,options);
    const result = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(result.error || '本機專案服務目前沒有回應。');
    return result;
  }

  function snapshot() {
    return {
      text:find('draftText').textContent, prompt:find('aiPrompt').textContent,
      scene_label:find('draftScene').textContent, length_label:find('draftLength').textContent,
      scene:selectedScene, emotion:find('emotionSelect').value, length:find('lengthSelect').value,
      custom_scenes:defaultScenes.slice(originalScenes.length).map(([name]) => name),
      imported_transcript:find('transcriptText').value, segments:[...segmentedSentences],
    };
  }

  function saveCurrentDraft() {
    const project = activeVoiceProject;
    const draft = snapshot();
    const encoded = JSON.stringify(draft);
    const save = queuedSave.catch(() => {}).then(async () => {
      if (savedSnapshots.get(project) === encoded) return;
      await request(voiceProjectUrl('/api/project-draft',project),'POST',draft);
      savedSnapshots.set(project,encoded);
    });
    queuedSave = save;
    return save;
  }

  function renderDraft(data) {
    const draft = {...blankDraft,...data};
    defaultScenes.splice(originalScenes.length);
    for (const name of draft.custom_scenes) {
      if (!defaultScenes.some(([original]) => original === name)) defaultScenes.push([name,'plus-circle']);
    }
    selectedScene = defaultScenes.some(([name]) => name === draft.scene) ? draft.scene : originalScenes[0][0];
    for (const [id,key] of Object.entries({draftText:'text',aiPrompt:'prompt',draftScene:'scene_label',draftLength:'length_label'})) {
      find(id).textContent = draft[key];
    }
    for (const [id,key] of [['emotionSelect','emotion'],['lengthSelect','length']]) {
      const control = find(id);
      control.value = draft[key];
      if (!control.value) control.value = blankDraft[key];
    }
    find('customScene').value = '';
    find('folderInput').value = '';
    find('folderLabel').textContent = '尚未選取資料夾';
    find('folderStatus').textContent = '等待選取資料夾';
    find('transcriptFile').value = '';
    find('transcriptText').value = draft.imported_transcript;
    segmentedSentences = [...draft.segments];
    renderSegments();
    renderScenes();
  }

  function renderList() {
    select.replaceChildren(...projects.map(project => new Option(project.name,project.id)));
    select.value = activeVoiceProject;
  }

  function checkSwitch() {
    const gate = new CustomEvent('voice-project-before-change',{cancelable:true,detail:{}});
    if (!document.dispatchEvent(gate)) throw new Error(gate.detail.message);
  }

  function applyProject(project, draft) {
    activeVoiceProject = project.id;
    activeVoiceProjectName = project.name;
    renderDraft(draft);
    savedSnapshots.set(project.id,JSON.stringify(snapshot()));
    prepareRecordDocument('','');
    setRecordMode('line');
    find('takeStatus').textContent = '請先帶入這個專案的稿件。';
    for (const id of ['composer','recorder','studio']) find(id).classList.remove('open');
    find('voiceProjectStatus').textContent = project.id === 'default' ? originalStatus : project.name;
    find('voiceProjectTrainingStep').textContent = project.id === 'default'
      ? originalTrainingStep : '先整理本專案的訓練資料，再選擇模型或續訓檢查點。';
    for (const {description,original,summary} of originalNodeSummaries) {
      description.textContent = project.id === 'default' ? original : summary;
    }
    find('closeDetail').click();
    trainingStatus = undefined;
    trainingActionStatus.textContent = '';
    trainingPromptFallback.hidden = true;
    renderTrainingReadiness();
    refreshTrainingStatus();
    document.dispatchEvent(new Event('voice-project-changed'));
    try { localStorage.setItem('voice-active-project',project.id); } catch {}
    renderList();
    message.textContent = `已開啟「${project.name}」。`;
  }

  function setSwitching(value) {
    switching = value;
    select.disabled = newButton.disabled = form.querySelector('[type=submit]').disabled = value;
    main.inert = value;
  }

  select.onchange = async () => {
    const project = projects.find(item => item.id === select.value);
    select.value = activeVoiceProject;
    if (!project || project.id === activeVoiceProject || switching) return;
    setSwitching(true);
    try {
      checkSwitch();
      const {draft} = await request(voiceProjectUrl('/api/project-draft',project.id));
      await saveCurrentDraft();
      checkSwitch();
      applyProject(project,draft);
    } catch (error) { message.textContent = error.message; }
    finally { setSwitching(false); }
  };

  newButton.onclick = () => { form.hidden=false; nameField.focus(); };
  find('cancelVoiceProject').onclick = () => { form.hidden=true; nameField.value=''; };
  form.onsubmit = async event => {
    event.preventDefault();
    if (switching) return;
    const name = nameField.value.trim();
    if (!name) return;
    setSwitching(true);
    try {
      checkSwitch();
      await saveCurrentDraft();
      checkSwitch();
      if (creationRequest?.name !== name) creationRequest = {id:crypto.randomUUID().replaceAll('-',''),name};
      const {project} = await request('/api/projects','POST',creationRequest);
      if (!projects.some(item => item.id === project.id)) projects.push(project);
      renderList();
      checkSwitch();
      form.hidden = true;
      nameField.value = '';
      applyProject(project,null);
      creationRequest = undefined;
    } catch (error) { message.textContent = error.message; }
    finally { setSwitching(false); }
  };

  function autosave() {
    if (panel.hidden) return;
    saveCurrentDraft().catch(error => { message.textContent = error.message; });
  }
  for (const id of ['generateDraft','addScene','segmentText']) find(id).addEventListener('click',autosave);
  for (const id of ['emotionSelect','lengthSelect']) find(id).addEventListener('change',autosave);
  for (const id of ['transcriptText','segments']) find(id).addEventListener('input',autosave);
  document.addEventListener('voice-draft-changed',autosave);

  async function initialize() {
    main.inert = true;
    try {
      projects = (await request('/api/projects')).projects;
      let last;
      try { last = localStorage.getItem('voice-active-project'); } catch {}
      const project = projects.find(item => item.id === last) || projects[0];
      const {draft} = await request(voiceProjectUrl('/api/project-draft',project.id));
      checkSwitch();
      applyProject(project,draft);
      panel.hidden = false;
    } catch (error) {
      if (projects.length) {
        renderList();
        panel.hidden = false;
        message.textContent = error.message;
        select.disabled = newButton.disabled = true;
      }
    } finally {
      main.inert = false;
    }
  }

  initialize();
})();
