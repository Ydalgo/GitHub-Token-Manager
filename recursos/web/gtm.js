// GitHub Token Manager - Fuente unica de logica cliente para la guia web local
(function () {
  const cfg = window.__GTM_CONFIG__ || {};
  const CSRF = cfg.csrf || "";
  const PORTABLE_CFG = cfg.portableCfg || "";
  let setupPollTimer = null;

  function showOutput(id, data) {
    const el = document.getElementById(id);
    if (!el) return;
    el.style.display = "block";
    el.textContent = typeof data === "string" ? data : JSON.stringify(data, null, 2);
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

  async function refreshStatus() {
    const resp = await fetch("/api/status");
    const data = await resp.json();
    const git = (data.tools && data.tools.git) || {};
    document.getElementById("git-val").textContent = git.version || "No detectado";
    document.getElementById("git-badge").innerHTML = git.available
      ? '<span class="badge ok">Instalado</span>'
      : '<span class="badge warn">Falta instalar</span>';
    document.getElementById("btn-install-git-card").style.display = git.available ? "none" : "inline-block";
    document.getElementById("cfg-val").textContent = data.configured ? "Lista" : "Sin configurar";
    document.getElementById("cfg-badge").innerHTML = data.configured
      ? '<span class="badge ok">Configurado</span>'
      : '<span class="badge warn">Pendiente</span>';
    document.getElementById("ses-val").textContent = data.session_active ? "Conectada" : "Inactiva";
    document.getElementById("ses-badge").innerHTML = data.session_active
      ? '<span class="badge ok">Activa</span>'
      : '<span class="badge info">Sin sesion</span>';
    if (data.platform && data.platform.config_dir) {
      document.getElementById("cfg-dir-input").value = data.platform.config_dir;
    }
  }

  async function saveConfigDir() {
    const val = document.getElementById("cfg-dir-input").value.trim();
    if (!val) {
      showOutput("out-cfg", "Escribe una ruta valida antes de guardar.");
      return;
    }
    const res = await postApi("/api/config-dir", { config_dir: val });
    showOutput("out-cfg", res);
    await refreshStatus();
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
      showOutput("out-git", "Error instalando Git: " + err);
    } finally {
      btn1.disabled = false;
      btn2.disabled = false;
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
    } catch (_) {}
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
      showOutput("out-setup", "Pestaña abierta en " + res.start_url + ". Pulsa el boton verde 'Create GitHub App' en GitHub y espera aqui...");
      if (setupPollTimer) clearInterval(setupPollTimer);
      setupPollTimer = setInterval(pollSetupStatus, 1500);
    } catch (err) {
      btn.disabled = false;
      showOutput("out-setup", "Error al iniciar el asistente: " + err);
    }
  }

  async function runSetupExisting() {
    const appId = document.getElementById("existing-app-id").value.trim();
    const keyPath = document.getElementById("existing-key-path").value.trim();
    if (!appId || !keyPath) {
      showOutput("out-setup", "Indica el App ID y la ruta al archivo .pem.");
      return;
    }
    showOutput("out-setup", "Guardando configuracion de GitHub App existente...");
    try {
      const res = await postApi("/api/setup/existing", { app_id: appId, key_path: keyPath });
      showOutput("out-setup", res);
      await refreshStatus();
    } catch (err) {
      showOutput("out-setup", "Error al conectar App existente: " + err);
    }
  }

  async function runSetupImport() {
    const importPath = document.getElementById("import-key-path").value.trim();
    const passphrase = document.getElementById("import-passphrase").value;
    if (!importPath || !passphrase) {
      showOutput("out-setup", "Indica la ruta del archivo .gtmpem y su frase de paso.");
      return;
    }
    showOutput("out-setup", "Importando clave cifrada...");
    try {
      const res = await postApi("/api/setup/import", { import_key_path: importPath, passphrase: passphrase });
      showOutput("out-setup", res);
      await refreshStatus();
    } catch (err) {
      showOutput("out-setup", "Error al importar clave cifrada: " + err);
    }
  }

  async function runDoctor() {
    showOutput("out-doctor", "Comprobando configuracion y conexion con GitHub...");
    try {
      const res = await postApi("/api/doctor", {});
      showOutput("out-doctor", res);
      await refreshStatus();
    } catch (err) {
      showOutput("out-doctor", "Error en diagnostico: " + err);
    }
  }

  async function runIntegrate() {
    showOutput("out-doctor", "Instalando conector en editores de IA detectados...");
    try {
      const res = await postApi("/api/integrate", {});
      showOutput("out-doctor", res);
    } catch (err) {
      showOutput("out-doctor", "Error al integrar: " + err);
    }
  }

  async function shutdownServer() {
    try {
      await postApi("/api/shutdown", {});
    } catch (_) {}
    document.body.innerHTML = "<div class='wrap'><div class='step'><h2>Programa cerrado</h2><p>El servidor web y la consola de GitHub Token Manager se han cerrado. Ya puedes cerrar esta pestaña.</p></div></div>";
  }

  window.gtm = {
    refreshStatus,
    saveConfigDir,
    usePortableDir,
    installGit,
    runSetup,
    runSetupExisting,
    runSetupImport,
    runDoctor,
    runIntegrate,
    shutdownServer
  };
})();
