"use strict";

const config = globalThis.CAIRN_BRIDGE_CONFIG || {};
const healthEl = document.getElementById("health");
const titleEl = document.getElementById("page-title");
const urlEl = document.getElementById("page-url");
const messageEl = document.getElementById("message");
const currentButton = document.getElementById("sync-current");
const allButton = document.getElementById("sync-all");

function setHealth(text, kind) {
  healthEl.textContent = text;
  healthEl.className = `badge ${kind}`;
}

function setMessage(text, kind = "") {
  messageEl.textContent = text;
  messageEl.className = `message ${kind}`.trim();
}

function setBusy(busy) {
  currentButton.disabled = busy;
  allButton.disabled = busy;
}

function isConfigured() {
  return Boolean(config.endpoint && config.token);
}

function isGrapeUrl(value) {
  try {
    const url = new URL(value);
    return url.protocol === "https:" && url.hostname === "pt.sjtu.edu.cn";
  } catch {
    return false;
  }
}

function inferredKind(pageUrl) {
  const pathname = new URL(pageUrl).pathname.toLowerCase();
  if (pathname.endsWith("/usercp.php")) return "usercp";
  if (pathname.endsWith("/torrents.php")) return "torrents";
  if (pathname.endsWith("/details.php")) return "details";
  return "page";
}

async function currentActiveTab() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  return tab || null;
}

async function checkHealth() {
  if (!isConfigured()) {
    setHealth("未配置", "bad");
    setMessage("请先运行 bridge-init 和安装脚本，然后重新加载扩展。", "bad");
    return false;
  }
  try {
    const response = await fetch(config.healthEndpoint, { cache: "no-store" });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const data = await response.json();
    setHealth(data.ok ? "本地桥在线" : "本地桥异常", data.ok ? "ok" : "bad");
    return Boolean(data.ok);
  } catch (error) {
    setHealth("本地桥离线", "bad");
    setMessage(`无法连接 ${config.healthEndpoint}；请先启动本地桥。`, "bad");
    return false;
  }
}

function sanitizeDocument() {
  const clone = document.documentElement.cloneNode(true);
  clone.querySelectorAll("script, style, noscript, template").forEach((node) => node.remove());
  clone.querySelectorAll("input, textarea, select, button").forEach((node) => node.remove());
  clone.querySelectorAll('meta[name*="csrf" i], meta[name*="token" i]').forEach((node) => node.remove());
  const sensitiveParam = /(?:^|[?&])(?:passkey|token|auth|authorization|key|session|cookie|password)=/i;
  for (const node of clone.querySelectorAll("[href], [src], [action]")) {
    for (const attr of ["href", "src", "action"]) {
      const value = node.getAttribute(attr);
      if (value && sensitiveParam.test(value)) node.removeAttribute(attr);
    }
  }
  return {
    url: location.href,
    title: document.title,
    html: `<!doctype html>\n${clone.outerHTML}`,
    hasPasswordInput: Boolean(document.querySelector('input[type="password"]'))
  };
}

async function waitForTabReady(tabId) {
  const current = await chrome.tabs.get(tabId);
  if (current.status === "complete") return current;
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      chrome.tabs.onUpdated.removeListener(onUpdated);
      reject(new Error("页面加载超时"));
    }, 45000);
    function onUpdated(updatedId, changeInfo, tab) {
      if (updatedId !== tabId || changeInfo.status !== "complete") return;
      clearTimeout(timer);
      chrome.tabs.onUpdated.removeListener(onUpdated);
      resolve(tab);
    }
    chrome.tabs.onUpdated.addListener(onUpdated);
  });
}

async function findOrOpen(pathname) {
  const tabs = await chrome.tabs.query({ url: "https://pt.sjtu.edu.cn/*" });
  const existing = tabs.find((tab) => {
    try {
      return new URL(tab.url).pathname.toLowerCase() === pathname;
    } catch {
      return false;
    }
  });
  if (existing) return { tab: existing, created: false };
  const tab = await chrome.tabs.create({
    url: `https://pt.sjtu.edu.cn${pathname}`,
    active: false
  });
  await waitForTabReady(tab.id);
  return { tab: await chrome.tabs.get(tab.id), created: true };
}

async function captureTab(tab) {
  if (!tab || !tab.id || !isGrapeUrl(tab.url)) {
    throw new Error("当前标签页不是 pt.sjtu.edu.cn");
  }
  const [injection] = await chrome.scripting.executeScript({
    target: { tabId: tab.id },
    func: sanitizeDocument
  });
  const captured = injection && injection.result;
  if (!captured) throw new Error("页面读取失败");
  if (captured.hasPasswordInput) throw new Error("葡萄仍未登录，请先在 Edge 完成登录");
  return captured;
}

async function sendCapture(captured) {
  const response = await fetch(config.endpoint, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-Cairn-Bridge-Token": config.token
    },
    body: JSON.stringify({
      url: captured.url,
      kind: inferredKind(captured.url),
      capturedAt: new Date().toISOString(),
      html: captured.html
    })
  });
  let data = {};
  try {
    data = await response.json();
  } catch {
    // Keep the HTTP status as the useful error when the server is not JSON.
  }
  if (!response.ok) {
    throw new Error(data.error || `本地桥拒绝请求（HTTP ${response.status}）`);
  }
  return data.capture;
}

async function syncCurrent() {
  setBusy(true);
  setMessage("正在读取当前页面…");
  try {
    if (!(await checkHealth())) return;
    const tab = await currentActiveTab();
    const captured = await captureTab(tab);
    const record = await sendCapture(captured);
    setMessage(`已交给 Cairn：${record.kind} · ${record.bytes} bytes`, "ok");
  } catch (error) {
    setMessage(error.message || String(error), "bad");
  } finally {
    setBusy(false);
  }
}

async function syncAll() {
  setBusy(true);
  setMessage("正在打开并读取账号页与种子列表…");
  const created = [];
  try {
    if (!(await checkHealth())) return;
    const results = [];
    for (const pathname of ["/usercp.php", "/torrents.php"]) {
      const found = await findOrOpen(pathname);
      if (found.created) created.push(found.tab.id);
      const captured = await captureTab(found.tab);
      results.push(await sendCapture(captured));
    }
    const total = results.reduce((sum, item) => sum + Number(item.bytes || 0), 0);
    setMessage(`已同步 ${results.length} 页，共 ${total} bytes。Cairn 现在可以读取葡萄。`, "ok");
  } catch (error) {
    setMessage(error.message || String(error), "bad");
  } finally {
    if (created.length) {
      chrome.tabs.remove(created).catch(() => {});
    }
    setBusy(false);
  }
}

async function initialize() {
  const tab = await currentActiveTab();
  if (tab) {
    titleEl.textContent = tab.title || "未命名页面";
    urlEl.textContent = tab.url || "";
  }
  currentButton.addEventListener("click", syncCurrent);
  allButton.addEventListener("click", syncAll);
  await checkHealth();
}

initialize().catch((error) => {
  setHealth("扩展异常", "bad");
  setMessage(error.message || String(error), "bad");
});
