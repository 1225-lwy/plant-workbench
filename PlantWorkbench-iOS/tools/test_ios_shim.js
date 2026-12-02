// 用 Node 打桩 DOM 来跑 native-shim-ios.js 的导出逻辑：
// 确认「Blob + <a download>」会被拦下、读成 base64、通过 messageHandlers 交给原生，
// 而不是走浏览器默认下载；同时确认普通链接仍然走默认行为。
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const shimPath = path.join(__dirname, "..", "PlantWorkbench", "native-shim-ios.js");
const shimSource = fs.readFileSync(shimPath, "utf8");

const messages = [];
let defaultClicks = 0;
let blobCounter = 0;

class FakeFileReader {
  readAsDataURL(blob) {
    blob.arrayBuffer().then((buffer) => {
      const type = blob.type || "application/octet-stream";
      this.result = "data:" + type + ";base64," + Buffer.from(buffer).toString("base64");
      if (typeof this.onload === "function") this.onload();
    }).catch((error) => {
      this.error = error;
      if (typeof this.onerror === "function") this.onerror();
    });
  }
}

function FakeAnchor() {
  this._attributes = {};
  this._href = "";
}

FakeAnchor.prototype.setAttribute = function (key, value) {
  this._attributes[key] = value;
};
FakeAnchor.prototype.getAttribute = function (key) {
  return Object.prototype.hasOwnProperty.call(this._attributes, key) ? this._attributes[key] : null;
};
Object.defineProperty(FakeAnchor.prototype, "href", {
  get() { return this._href; },
  set(value) { this._href = value; },
});
FakeAnchor.prototype.click = function () {
  defaultClicks += 1;
};

class FakeMutationObserver {
  constructor(callback) { this.callback = callback; }
  observe() {}
  disconnect() {}
}

function createContext() {
  const context = {
    console,
    Promise,
    Array,
    Object,
    String,
    Error,
    Buffer,
    decodeURIComponent,
    encodeURIComponent,
    unescape,
    btoa: (value) => Buffer.from(value, "binary").toString("base64"),
    FileReader: FakeFileReader,
    MutationObserver: FakeMutationObserver,
    HTMLAnchorElement: FakeAnchor,
    setTimeout,
    document: {
      addEventListener: () => {},
      querySelectorAll: () => [],
      body: { nodeType: 1 },
    },
  };
  context.URL = {
    createObjectURL(blob) {
      blobCounter += 1;
      return "blob:plantapp/" + blobCounter;
    },
    revokeObjectURL() {},
  };
  context.window = {
    webkit: {
      messageHandlers: {
        plantBridge: {
          postMessage(payload) {
            messages.push(payload);
          },
        },
      },
    },
  };
  context.window.URL = context.URL;
  return context;
}

function assert(condition, message) {
  if (!condition) {
    console.error("FAIL:", message);
    process.exitCode = 1;
    return false;
  }
  console.log("  ok  ", message);
  return true;
}

async function main() {
  const context = createContext();
  vm.createContext(context);
  vm.runInContext(shimSource, context, { filename: "native-shim-ios.js" });

  assert(context.window.__plantNativeShim === true, "shim 已安装到页面（__plantNativeShim = true）");

  // 1. 模拟网页导出：Blob + <a download> + click()
  const exported = JSON.stringify({ version: 2, plants: [{ name: "龟背竹" }] });
  const blob = new Blob([exported], { type: "application/json" });
  const url = context.URL.createObjectURL(blob);

  const anchor = new context.HTMLAnchorElement();
  anchor.setAttribute("download", "养花工作台备份-2026-12-02.json");
  anchor.href = url;
  anchor.click();

  await new Promise((resolve) => setTimeout(resolve, 60));

  assert(messages.length === 1, "超链接点击被拦下，只发出 1 条桥接消息（实际 " + messages.length + "）");
  if (messages.length === 1) {
    const message = messages[0];
    assert(message.action === "saveFile", "action = saveFile");
    assert(message.name === "养花工作台备份-2026-12-02.json", "文件名原样传过去: " + message.name);
    assert(message.mime === "application/json", "mime = application/json（实际 " + message.mime + "）");
    const decoded = Buffer.from(message.base64, "base64").toString("utf8");
    assert(decoded === exported, "base64 还原后与原始 JSON 完全一致");
  }
  assert(defaultClicks === 0, "没有触发浏览器默认下载（defaultClicks = " + defaultClicks + "）");

  // 2. data: URL 场景
  messages.length = 0;
  const dataAnchor = new context.HTMLAnchorElement();
  dataAnchor.setAttribute("download", "note.txt");
  dataAnchor.href = "data:text/plain;base64," + Buffer.from("hello").toString("base64");
  dataAnchor.click();
  await new Promise((resolve) => setTimeout(resolve, 30));
  assert(messages.length === 1 && messages[0].name === "note.txt", "data: URL 同样走原生保存");
  if (messages.length === 1) {
    assert(Buffer.from(messages[0].base64, "base64").toString() === "hello", "data: URL 内容正确");
  }

  // 3. 普通链接不应被影响
  messages.length = 0;
  defaultClicks = 0;
  const plainAnchor = new context.HTMLAnchorElement();
  plainAnchor.href = "https://example.com/";
  plainAnchor.click();
  assert(defaultClicks === 1, "普通链接照常走默认行为");
  assert(messages.length === 0, "普通链接没有误发桥接消息");

  // 4. 文件名里的非法字符会被替换
  messages.length = 0;
  const dirtyBlob = new Blob(["{}"], { type: "application/json" });
  const dirtyAnchor = new context.HTMLAnchorElement();
  dirtyAnchor.setAttribute("download", "a/b:c.json");
  dirtyAnchor.href = context.URL.createObjectURL(dirtyBlob);
  dirtyAnchor.click();
  await new Promise((resolve) => setTimeout(resolve, 40));
  assert(messages.length === 1 && messages[0].name === "a_b_c.json", "路径/冒号被清洗: " + (messages[0] && messages[0].name));

  console.log(process.exitCode ? "\n有断言失败" : "\n全部断言通过");
}

main().catch((error) => {
  console.error("测试异常:", error);
  process.exit(1);
});
