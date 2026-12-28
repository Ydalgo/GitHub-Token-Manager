// GitHub Token Manager - Logica cliente interactiva para la guia web local
(function () {
  const cfg = window.__GTM_CONFIG__ || {};
  const CSRF = cfg.csrf || "";
  const PORTABLE_CFG = cfg.portableCfg || "";
  let setupPollTimer = null;
  let loginPollTimer = null;
  let currentRecommendedStep = 1;
  let doctorVerified = false;
  const manualStepState = {};

  function setBadge(el, text, variant) {
    if (!el) return;
    el.textContent = "";
    const span = document.createElement("span");
    span.className = "badge " + (variant || "info");
    span.textContent = text;
    el.appendChild(span);
  }

  function showOutput(id, data, levelHint) {
    const el = document.getElementById(id);
    if (!el) return;
    el.textContent = "";
    el.className = "output";
    el.style.display = "block";

    if (typeof data === "string") {
      el.classList.add(levelHint || "info");
      const msg = document.createElement("div");
      msg.className = "output-title";
      msg.textContent = data;
      el.appendChild(msg);
      return;
    }

    const ok = Boolean(data && data.ok !== false && !data.error);
    el.classList.add(ok ? "ok" : "err");

    const title = document.createElement("div");
    title.className = "output-title";
    if (ok) {
      title.textContent = data.message || (data.data && data.data.message) || "Operacion completada correctamente.";
    } else {
      const errMsg = (data && data.error && data.error.message) || data.message || "Ocurrio un error al ejecutar la accion.";
      title.textContent = "Error: " + errMsg;
    }
    el.appendChild(title);

    const payload = (data && data.data) || data || {};
    if (Array.isArray(payload.checks) && payload.checks.length > 0) {
      const list = document.createElement("ul");
      list.className = "check-list";
      payload.checks.forEach(function (chk) {
        const li = document.createElement("li");
        li.className = "check-item";
        const mark = chk.status === "ok" ? "[OK] " : "[!] ";
        li.textContent = mark + (chk.name || "comprobacion") + ": " + (chk.detail || chk.status || "");
        list.appendChild(li);
      });
      el.appendChild(list);
    }

    if (payload.next_step) {
      const hint = document.createElement("div");
      hint.className = "output-hint";
      hint.textContent = "Siguiente paso: " + payload.next_step;
      el.appendChild(hint);
    } else if (data && data.error && data.error.sugerencia) {
      const hint = document.createElement("div");
      hint.className = "output-hint";
      hint.textContent = "Sugerencia: " + data.error.sugerencia;
      el.appendChild(hint);
    }

    const details = document.createElement("details");
    details.style.marginTop = "8px";
    const summary = document.createElement("summary");
    summary.textContent = "Ver detalle tecnico (JSON)";
    const pre = document.createElement("pre");
    pre.textContent = JSON.stringify(data, null, 2);
    details.appendChild(summary);
    details.appendChild(pre);
    el.appendChild(details);
  }

  async function postApi(path, body) {
    const resp = await fetch(path, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-GTM-Token": CSRF
      },
      body: JSON.stringify(body || {})
    });
    const text = await resp.text();
    try {
      return JSON.parse(text);
    } catch (_) {
      return { ok: false, error: { message: text || ("HTTP " + resp.status) } };
    }
  }

  function setStepCollapsed(stepNum, collapsed) {
    const sec = document.getElementById("step-" + stepNum);
    const btn = document.getElementById("toggle-step-" + stepNum);
    if (sec) sec.classList.toggle("collapsed", collapsed);
    if (btn) btn.textContent = collapsed ? "Mostrar" : "Ocultar";
  }

  function toggleStep(stepNum, forceExpand) {
    const sec = document.getElementById("step-" + stepNum);
    if (!sec) return;
    const nextCollapsed = forceExpand === true ? false : !sec.classList.contains("collapsed");
    manualStepState[stepNum] = nextCollapsed ? "collapsed" : "expanded";
    setStepCollapsed(stepNum, nextCollapsed);
  }

  function updateStepper(gitOk, pyjwtOk, configured, sessionActive) {
    const readyAuth = configured || sessionActive;
    if (!gitOk) {
      currentRecommendedStep = 1;
    } else if (!readyAuth) {
      currentRecommendedStep = 2;
    } else {
      currentRecommendedStep = 4;
    }

    const bannerText = document.getElementById("next-banner-text");
    if (bannerText) {
      if (!gitOk) {
        bannerText.textContent = "Instala Git en el Paso 1 para poder trabajar con repositorios.";
      } else if (!readyAuth) {
        bannerText.textContent = "Inicia sesion rapido con GitHub en el Paso 2 (sin crear App) o conecta tu propia GitHub App.";
      } else if (!doctorVerified) {
        bannerText.textContent = "Tu cuenta esta lista. Puedes conectar tus editores de IA o ejecutar el diagnostico en el Paso 4.";
      } else {
        bannerText.textContent = "Todo verificado y listo. Ya puedes usar GitHub Token Manager desde tus proyectos o editores.";
      }
    }

    const pills = [
      { id: "pill-1", done: gitOk, step: 1 },
      { id: "pill-2", done: readyAuth, step: 2 },
      { id: "pill-3", done: readyAuth, step: 3 },
      { id: "pill-4", done: doctorVerified, step: 4 }
    ];
    pills.forEach(function (p) {
      const el = document.getElementById(p.id);
      if (!el) return;
      el.classList.remove("active", "done");
      if (p.done) el.classList.add("done");
      if (p.step === currentRecommendedStep) el.classList.add("active");
      if (!manualStepState[p.step]) {
        setStepCollapsed(p.step, p.done && (p.step !== currentRecommendedStep || doctorVerified));
      }
    });

    [1, 2, 3, 4].forEach(function (n) {
      const sec = document.getElementById("step-" + n);
      if (sec) sec.classList.toggle("current", n === currentRecommendedStep && !doctorVerified);
    });

    setBadge(document.getElementById("step1-badge"), gitOk ? "Listo" : "Pendiente", gitOk ? "ok" : "warn");
    setBadge(document.getElementById("step2-badge"), readyAuth ? "Listo" : "Pendiente", readyAuth ? "ok" : "warn");
    setBadge(document.getElementById("step3-badge"), readyAuth ? "Completado / Opcional" : "Despues del Paso 2", readyAuth ? "ok" : "info");
    setBadge(document.getElementById("step4-badge"), doctorVerified ? "Listo" : "Verificacion", doctorVerified ? "ok" : "info");
  }

  function goToStep(stepNum) {
    toggleStep(stepNum, true);
    const el = document.getElementById("step-" + stepNum);
    if (el) el.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  function focusCurrentStep() {
    goToStep(currentRecommendedStep);
  }

  function selectSetupTab(tabName) {
    ["oauth", "new", "existing", "import"].forEach(function (name) {
      const btn = document.getElementById("tab-btn-" + name);
      const panel = document.getElementById("tab-panel-" + name);
      const active = name === tabName;
      if (btn) btn.classList.toggle("active", active);
      if (panel) panel.classList.toggle("active", active);
    });
  }

  async function refreshStatus() {
    try {
      const resp = await fetch("/api/status");
      const data = await resp.json();
      const git = (data.tools && data.tools.git) || {};
      const gitOk = Boolean(git.available);
      const pyjwtOk = Boolean(data.pyjwt_available);
      const configured = Boolean(data.configured);

      document.getElementById("git-val").textContent = git.version || "No detectado";
      setBadge(document.getElementById("git-badge"), gitOk ? "Instalado" : "Falta instalar", gitOk ? "ok" : "warn");
      document.getElementById("btn-install-git-card").style.display = gitOk ? "none" : "inline-block";

      const pyjwtVal = document.getElementById("pyjwt-val");
      const pyjwtBtnCard = document.getElementById("btn-install-pyjwt-card");
      const pyjwtBtnStep = document.getElementById("btn-install-pyjwt-step");
      if (pyjwtVal) pyjwtVal.textContent = pyjwtOk ? "Instalado" : "Falta instalar";
      setBadge(document.getElementById("pyjwt-badge"), pyjwtOk ? "Listo" : "Necesario para App", pyjwtOk ? "ok" : "warn");
      if (pyjwtBtnCard) pyjwtBtnCard.style.display = pyjwtOk ? "none" : "inline-block";
      if (pyjwtBtnStep) pyjwtBtnStep.style.display = pyjwtOk ? "none" : "inline-block";

      document.getElementById("cfg-val").textContent = configured ? "Lista" : "Sin configurar";
      setBadge(document.getElementById("cfg-badge"), configured ? "Configurado" : "Pendiente", configured ? "ok" : "warn");

      document.getElementById("ses-val").textContent = data.session_active ? "Conectada" : "Inactiva";
      setBadge(document.getElementById("ses-badge"), data.session_active ? "Activa" : "Sin sesion", data.session_active ? "ok" : "info");

      if (data.platform && data.platform.config_dir) {
        document.getElementById("cfg-dir-input").value = data.platform.config_dir;
      }

      updateStepper(gitOk, pyjwtOk, configured, Boolean(data.session_active));
    } catch (err) {
      showOutput("out-doctor", { ok: false, error: { message: "No se pudo actualizar el estado: " + err } });
    }
  }

  async function saveConfigDir() {
    const val = document.getElementById("cfg-dir-input").value.trim();
    if (!val) {
      showOutput("out-cfg", "Escribe una ruta valida antes de guardar.", "warn");
      return;
    }
    const res = await postApi("/api/config-dir", { config_dir: val });
    showOutput("out-cfg", res);
    await refreshStatus();
  }

  async function browsePath(targetInputId, mode, fileFilter, outId) {
    try {
      const res = await postApi("/api/browse", { mode: mode || "file", filter: fileFilter || "" });
      if (res && res.ok && res.path) {
        const inputEl = document.getElementById(targetInputId);
        if (inputEl) inputEl.value = res.path;
      } else if (res && !res.ok && outId) {
        showOutput(outId, res);
      }
    } catch (err) {
      if (outId) {
        showOutput(outId, { ok: false, error: { message: "No se pudo abrir el explorador de archivos: " + err } });
      }
    }
  }

  async function usePortableDir() {
    if (!PORTABLE_CFG) return;
    document.getElementById("cfg-dir-input").value = PORTABLE_CFG;
    await saveConfigDir();
  }

  async function installGit() {
    const btn1 = document.getElementById("btn-install-git-card");
    const btn2 = document.getElementById("btn-install-git-step");
    btn1.disabled = true;
    btn2.disabled = true;
    showOutput("out-git", "Consultando ultima version oficial de Git, verificando SHA-256 e instalando en silencio... Esto puede tardar unos segundos.");
    try {
      const res = await postApi("/api/git/install", {});
      showOutput("out-git", res);
      await refreshStatus();
    } catch (err) {
      showOutput("out-git", { ok: false, error: { message: "Error instalando Git: " + err } });
    } finally {
      btn1.disabled = false;
      btn2.disabled = false;
    }
  }

  async function installPyJwt() {
    const btn1 = document.getElementById("btn-install-pyjwt-card");
    const btn2 = document.getElementById("btn-install-pyjwt-step");
    if (btn1) btn1.disabled = true;
    if (btn2) btn2.disabled = true;
    showOutput("out-git", "Instalando PyJWT y cryptography en el entorno Python de GTM... Esto puede tardar unos segundos.");
    try {
      const res = await postApi("/api/bootstrap", {});
      showOutput("out-git", res);
      await refreshStatus();
    } catch (err) {
      showOutput("out-git", { ok: false, error: { message: "Error instalando PyJWT: " + err } });
    } finally {
      if (btn1) btn1.disabled = false;
      if (btn2) btn2.disabled = false;
    }
  }

  async function pollSetupStatus() {
    try {
      const resp = await fetch("/api/setup/status");
      const st = await resp.json();
      if (st.done) {
        clearInterval(setupPollTimer);
        setupPollTimer = null;
        document.getElementById("btn-setup").disabled = false;
        showOutput("out-setup", st);
        await refreshStatus();
      }
    } catch (_) {
      // Reintento en el siguiente intervalo
    }
  }

  async function pollLoginStatus() {
    try {
      const resp = await fetch("/api/login/status");
      const st = await resp.json();
      if (st.done) {
        clearInterval(loginPollTimer);
        loginPollTimer = null;
        const btn = document.getElementById("btn-oauth-login");
        if (btn) btn.disabled = false;
        showOutput("out-setup", st);
        await refreshStatus();
      }
    } catch (_) {
      // Reintento en el siguiente intervalo
    }
  }

  function copyOAuthCode() {
    const codeEl = document.getElementById("oauth-user-code");
    const code = codeEl ? codeEl.textContent.trim() : "";
    if (!code) return;
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(code).catch(function () {});
    }
  }

  async function startDeviceLogin() {
    const btn = document.getElementById("btn-oauth-login");
    if (btn) btn.disabled = true;
    showOutput("out-setup", "Solicitando codigo de acceso a GitHub...");
    try {
      const res = await postApi("/api/login/start", {});
      if (!res.ok || !res.user_code) {
        if (btn) btn.disabled = false;
        showOutput("out-setup", res);
        return;
      }
      const codeEl = document.getElementById("oauth-user-code");
      const linkEl = document.getElementById("oauth-verify-link");
      const boxEl = document.getElementById("oauth-code-box");
      if (codeEl) codeEl.textContent = res.user_code;
      if (linkEl) linkEl.href = res.verification_uri || "https://github.com/login/device";
      if (boxEl) boxEl.style.display = "block";
      window.open(res.verification_uri || "https://github.com/login/device", "_blank", "noopener");
      showOutput("out-setup", "Codigo listo (" + res.user_code + "). Pegalo en GitHub para autorizar tu cuenta y espera aqui...");
      if (loginPollTimer) clearInterval(loginPollTimer);
      loginPollTimer = setInterval(pollLoginStatus, 2000);
    } catch (err) {
      if (btn) btn.disabled = false;
      showOutput("out-setup", { ok: false, error: { message: "Error iniciando sesion: " + err } });
    }
  }

  async function runSetup() {
    const btn = document.getElementById("btn-setup");
    const appName = document.getElementById("app-name").value.trim() || "mi-gtm-personal";
    btn.disabled = true;
    showOutput("out-setup", "Preparando asistente en tu navegador actual...");
    try {
      const res = await postApi("/api/setup/start", { app_name: appName });
      if (!res.ok || !res.start_url) {
        btn.disabled = false;
        showOutput("out-setup", res);
        return;
      }
      const link = document.getElementById("setup-manual-link");
      link.href = res.start_url;
      document.getElementById("setup-link-box").style.display = "block";
      window.open(res.start_url, "_blank", "noopener");
      showOutput("out-setup", "Pestaña abierta en GitHub. Pulsa el boton verde 'Create GitHub App' alli y vuelve aqui; esta pagina detectara el resultado automaticamente.");
      if (setupPollTimer) clearInterval(setupPollTimer);
      setupPollTimer = setInterval(pollSetupStatus, 1500);
    } catch (err) {
      btn.disabled = false;
      showOutput("out-setup", { ok: false, error: { message: "Error al iniciar el asistente: " + err } });
    }
  }

  async function runSetupExisting() {
    const appId = document.getElementById("existing-app-id").value.trim();
    const keyPath = document.getElementById("existing-key-path").value.trim();
    if (!appId || !keyPath) {
      showOutput("out-setup", "Indica el App ID y la ruta al archivo .pem.", "warn");
      return;
    }
    showOutput("out-setup", "Guardando configuracion de GitHub App existente...");
    try {
      const res = await postApi("/api/setup/existing", { app_id: appId, key_path: keyPath });
      showOutput("out-setup", res);
      await refreshStatus();
    } catch (err) {
      showOutput("out-setup", { ok: false, error: { message: "Error al conectar App existente: " + err } });
    }
  }

  async function runSetupImport() {
    const importPath = document.getElementById("import-key-path").value.trim();
    const passphrase = document.getElementById("import-passphrase").value;
    if (!importPath || !passphrase) {
      showOutput("out-setup", "Indica la ruta del archivo .gtmpem y su frase de paso.", "warn");
      return;
    }
    showOutput("out-setup", "Importando clave cifrada...");
    try {
      const res = await postApi("/api/setup/import", { import_key_path: importPath, passphrase: passphrase });
      showOutput("out-setup", res);
      await refreshStatus();
    } catch (err) {
      showOutput("out-setup", { ok: false, error: { message: "Error al importar clave cifrada: " + err } });
    }
  }

  async function runDoctor() {
    showOutput("out-doctor", "Comprobando configuracion y conexion con GitHub...");
    try {
      const res = await postApi("/api/doctor", {});
      if (res && res.ok) {
        doctorVerified = true;
      }
      showOutput("out-doctor", res);
      await refreshStatus();
    } catch (err) {
      showOutput("out-doctor", { ok: false, error: { message: "Error en diagnostico: " + err } });
    }
  }

  async function verifyInstallation() {
    goToStep(4);
    await runDoctor();
  }

  async function runIntegrate() {
    showOutput("out-doctor", "Instalando conector en editores de IA detectados...");
    try {
      const res = await postApi("/api/integrate", {});
      showOutput("out-doctor", res);
      await refreshStatus();
    } catch (err) {
      showOutput("out-doctor", { ok: false, error: { message: "Error al integrar: " + err } });
    }
  }

  async function shutdownServer() {
    try {
      await postApi("/api/shutdown", {});
    } catch (_) {}
    document.body.textContent = "";
    const wrap = document.createElement("div");
    wrap.className = "wrap";
    const step = document.createElement("div");
    step.className = "step";
    const h2 = document.createElement("h2");
    h2.textContent = "Programa cerrado";
    const p = document.createElement("p");
    p.textContent = "El servidor web y la consola de GitHub Token Manager se han cerrado. Ya puedes cerrar esta pestaña.";
    step.appendChild(h2);
    step.appendChild(p);
    wrap.appendChild(step);
    document.body.appendChild(wrap);
  }

  refreshStatus();

  window.gtm = {
    refreshStatus,
    saveConfigDir,
    browsePath,
    usePortableDir,
    installGit,
    installPyJwt,
    startDeviceLogin,
    copyOAuthCode,
    runSetup,
    runSetupExisting,
    runSetupImport,
    runDoctor,
    verifyInstallation,
    runIntegrate,
    goToStep,
    toggleStep,
    focusCurrentStep,
    selectSetupTab,
    shutdownServer
  };
})();
