import { test, expect } from "@playwright/test";

const SERVER = "http://llm.test";
const KB = "http://llm.test:8081";
const AMPUL = [
  { title: "Ampul", text: "Ampul, Thomas Edison'un 1879'da geliştirdiği aydınlatma aracıdır.", url: "https://tr.wikipedia.org/wiki/Ampul" },
  { title: "Thomas Edison", text: "Thomas Alva Edison, Amerikalı mucittir.", url: "https://tr.wikipedia.org/wiki/Thomas_Edison" },
];

/** Server-sent events body as llama-server streams it. */
function sse(pieces, timings = { prompt_n: 12, prompt_per_second: 25.1, predicted_n: pieces.length, predicted_per_second: 6.8 }) {
  const chunks = pieces.map((p) => ({ choices: [{ index: 0, delta: { content: p } }] }));
  chunks.push({ choices: [{ index: 0, delta: {}, finish_reason: "stop" }], timings });
  return chunks.map((c) => `data: ${JSON.stringify(c)}\n\n`).join("") + "data: [DONE]\n\n";
}

/** Mock llama-server. Returns the list of chat request bodies the page sent. */
async function mockServer(page, { healthy = true, reply = ["Merhaba", "!"], status = 200, kb = null } = {}) {
  const requests = [];
  requests.kb = [];
  // Knowledge base next to the server on :8081. null: unreachable. Array or function: search hits.
  await page.route(`${KB}/**`, (route) => {
    if (kb === null) return route.abort("connectionrefused");
    const url = new URL(route.request().url());
    if (url.pathname === "/health") return route.fulfill({ json: { status: "ok" } });
    requests.kb.push(url.searchParams.get("q"));
    if (kb === "error") return route.fulfill({ status: 500, json: { error: "boom" } });
    if (kb === "smalltalk") return route.fulfill({ json: { results: [], terms: [], ms: 0.1 } });
    const results = typeof kb === "function" ? kb(url.searchParams.get("q")) : kb;
    return route.fulfill({ json: { results, terms: ["x"], ms: 3.2 } });
  });
  await page.route(`${SERVER}/health`, (route) =>
    healthy ? route.fulfill({ json: { status: "ok" } }) : route.abort("connectionrefused"));
  await page.route(`${SERVER}/props`, (route) =>
    route.fulfill({ json: { default_generation_settings: { n_ctx: 2048 } } }));
  await page.route(`${SERVER}/v1/models`, (route) =>
    route.fulfill({ json: { data: [{ id: "/home/gemstone/models/Qwen3-0.6B-Q4_0.gguf" }] } }));
  await page.route(`${SERVER}/v1/chat/completions`, async (route) => {
    requests.push(JSON.parse(route.request().postData()));
    if (!healthy) return route.abort("connectionrefused");
    if (status !== 200) return route.fulfill({ status, body: "model crashed" });
    const pieces = typeof reply === "function" ? reply(requests.length) : reply;
    return route.fulfill({ status: 200, contentType: "text/event-stream", body: sse(pieces) });
  });
  return requests;
}

async function open(page, extra = {}) {
  await page.addInitScript(([server, extra]) => {
    if (!localStorage.getItem("t3llm.settings")) {
      localStorage.setItem("t3llm.settings", JSON.stringify({ server, ...extra }));
    }
  }, [SERVER, extra]);
  await page.goto("/chat.html");
}

test("empty state shows the connected model", async ({ page }) => {
  await mockServer(page);
  await open(page);
  await expect(page).toHaveTitle("T3 Gemstone LLM");
  await expect(page.getByRole("heading", { name: "Bulut yok. Model bu kartın içinde." })).toBeVisible();
  await expect(page.locator("#dot")).toHaveClass(/ok/);
  await expect(page.locator("#device")).toHaveAttribute("title", /Qwen3-0\.6B-Q4_0/);
  await expect(page.locator("#send")).toBeDisabled();
  await expect(page.locator("[data-info=model]")).toHaveText("Qwen3-0.6B-Q4_0");
  await expect(page.locator("[data-info=ctx]")).toHaveText("2.048 token");
});

test("suggestion sends a request and renders the streamed answer with stats", async ({ page }) => {
  const requests = await mockServer(page, { reply: ["**Edge AI**", " veriyi cihazda işler.\n\n", "- hızlı\n", "- özel"] });
  await open(page);
  await page.getByRole("button", { name: /Edge AI nedir/ }).click();

  const answer = page.locator(".answer").last();
  await expect(answer.locator("strong")).toHaveText("Edge AI");
  await expect(answer.locator("li")).toHaveText(["hızlı", "özel"]);
  await expect(page.locator(".user")).toHaveText("Edge AI nedir? Üç kısa maddeyle açıkla.");

  const stats = page.locator(".stats").last();
  await expect(stats).toContainText("Token4");
  await expect(stats).toContainText("6,8 token/sn");
  await expect(stats).toContainText("İstem12 token");
  await expect(stats.getByRole("button", { name: "Kopyala" })).toBeVisible();
  await expect(page.locator(".trace .tick")).toHaveCount(4);

  expect(requests).toHaveLength(1);
  const body = requests[0];
  expect(body.stream).toBe(true);
  expect(body.max_tokens).toBe(384);
  expect(body).toMatchObject({ temperature: 0.5, top_k: 40, top_p: 0.9, min_p: 0.05 });
  expect(body.messages[0].role).toBe("system");
  expect(body.messages[0].content).toContain("T3 Gemstone LLM");
  expect(body.messages.at(-1)).toEqual({ role: "user", content: "Edge AI nedir? Üç kısa maddeyle açıkla." });
});

test("follow-up turns carry the conversation history", async ({ page }) => {
  const requests = await mockServer(page, { reply: (n) => [n === 1 ? "Birinci" : "İkinci"] });
  await open(page);
  const input = page.getByRole("textbox", { name: "Mesaj" });
  await input.fill("ilk soru");
  await input.press("Enter");
  await expect(page.locator(".answer").first()).toHaveText("Birinci");
  await input.fill("ikinci soru");
  await input.press("Enter");
  await expect(page.locator(".answer").nth(1)).toHaveText("İkinci");
  const roles = requests[1].messages.map((m) => `${m.role}:${m.content}`);
  expect(roles.slice(1)).toEqual(["user:ilk soru", "assistant:Birinci", "user:ikinci soru"]);
});

test("Shift+Enter adds a new line instead of sending", async ({ page }) => {
  const requests = await mockServer(page);
  await open(page);
  const input = page.getByRole("textbox", { name: "Mesaj" });
  await input.fill("satır bir");
  await input.press("Shift+Enter");
  await input.pressSequentially("satır iki");
  await expect(input).toHaveValue("satır bir\nsatır iki");
  expect(requests).toHaveLength(0);
});

test("model output is escaped, not executed", async ({ page }) => {
  await mockServer(page, { reply: ['<img src=x onerror="window.pwned=1">', " [tıkla](javascript:alert(1))"] });
  await open(page);
  const input = page.getByRole("textbox", { name: "Mesaj" });
  await input.fill("test");
  await input.press("Enter");
  const answer = page.locator(".answer").last();
  await expect(answer).toContainText('<img src=x onerror="window.pwned=1">');
  await expect(answer.locator("img")).toHaveCount(0);
  await expect(answer.locator("a")).toHaveCount(0);
  expect(await page.evaluate(() => window.pwned)).toBeUndefined();
});

test("think blocks are removed from the final answer", async ({ page }) => {
  await mockServer(page, { reply: ["<think>\n\n</think>\n\n", "Cevap"] });
  await open(page);
  const input = page.getByRole("textbox", { name: "Mesaj" });
  await input.fill("soru");
  await input.press("Enter");
  await expect(page.getByRole("button", { name: "Kopyala" })).toBeVisible();
  await expect(page.locator(".answer").last()).toHaveText("Cevap");
});

test("unreachable server is reported with a fix", async ({ page }) => {
  await mockServer(page, { healthy: false });
  await open(page);
  await expect(page.locator("#dot")).toHaveClass(/bad/);
  await expect(page.locator("#device")).toHaveAttribute("title", /Sunucuya ulaşılamadı/);
  const input = page.getByRole("textbox", { name: "Mesaj" });
  await input.fill("merhaba");
  await input.press("Enter");
  await expect(page.locator(".error")).toContainText("llama-server çalışıyor mu");
});

test("server error status is shown", async ({ page }) => {
  await mockServer(page, { status: 500 });
  await open(page);
  const input = page.getByRole("textbox", { name: "Mesaj" });
  await input.fill("merhaba");
  await input.press("Enter");
  await expect(page.locator(".error")).toContainText("Sunucu 500 döndürdü: model crashed");
});

test("stop button aborts a running reply", async ({ page }) => {
  await mockServer(page);
  await page.route(`${SERVER}/v1/chat/completions`, () => new Promise(() => {})); // never answers
  await open(page);
  const input = page.getByRole("textbox", { name: "Mesaj" });
  await input.fill("uzun cevap");
  await input.press("Enter");
  const send = page.locator("#send");
  await expect(send).toHaveText("Durdur");
  await send.click();
  await expect(page.locator(".answer").last()).toContainText("Durduruldu.");
  await expect(send).toHaveText("Gönder");
});

test("settings are saved, cancel keeps the old values", async ({ page }) => {
  await mockServer(page);
  await open(page);
  await page.locator("#open-settings").click();
  await page.getByLabel("En fazla token").fill("64");
  await page.getByRole("button", { name: "Vazgeç" }).click();
  await expect(page.locator("#settings")).not.toBeVisible();
  expect(JSON.parse(await page.evaluate(() => localStorage.getItem("t3llm.settings"))).maxTokens).toBeUndefined();

  await page.locator("#open-settings").click();
  await page.getByLabel("En fazla token").fill("64");
  await page.getByRole("button", { name: "Kaydet" }).click();
  const saved = JSON.parse(await page.evaluate(() => localStorage.getItem("t3llm.settings")));
  expect(saved.maxTokens).toBe(64);
  expect(saved.server).toBe(SERVER);
});

test("new chat clears the conversation", async ({ page }) => {
  await mockServer(page);
  await open(page);
  const input = page.getByRole("textbox", { name: "Mesaj" });
  await input.fill("merhaba");
  await input.press("Enter");
  await expect(page.getByRole("button", { name: "Kopyala" })).toBeVisible();
  await page.locator("#new-chat").click();
  await expect(page.locator(".turn")).toHaveCount(0);
  await expect(page.getByRole("button", { name: /Edge AI nedir/ })).toBeVisible();
});

test.describe("renderMarkdown", () => {
  test.beforeEach(async ({ page }) => {
    await mockServer(page);
    await open(page);
  });

  const cases = [
    ["# Başlık", "<h3>Başlık</h3>"],
    ["`a<b`", "<p><code>a&lt;b</code></p>"],
    ["```\nx < 1\n```", "<pre><code>x &lt; 1</code></pre>"],
    ["1. bir\n2. iki", "<ol><li>bir</li><li>iki</li></ol>"],
    ["> alıntı", "<blockquote>alıntı</blockquote>"],
    ["*eğik* ve __kalın__", "<p><em>eğik</em> ve <strong>kalın</strong></p>"],
    ["[site](https://example.com)", '<p><a href="https://example.com" target="_blank" rel="noopener noreferrer">site</a></p>'],
    ["2 * 3 * 4", "<p>2 * 3 * 4</p>"],
    ["satır\nalt satır", "<p>satır<br>alt satır</p>"],
    ["```\nkapanmamış", "<pre><code>kapanmamış</code></pre>"],
    ["| A | B |\n|---|:-:|\n| **1** | 2 |", '<div class="table-wrap"><table><thead><tr><th>A</th><th>B</th></tr></thead>' +
      "<tbody><tr><td><strong>1</strong></td><td>2</td></tr></tbody></table></div>"],
    ["a | b", "<p>a | b</p>"],
    ["| tek satır |", "<p>| tek satır |</p>"],
  ];
  for (const [src, html] of cases) {
    test(`renders ${JSON.stringify(src)}`, async ({ page }) => {
      expect(await page.evaluate((s) => window.t3llm.renderMarkdown(s), src)).toBe(html);
    });
  }
});

test("on a phone nothing is wider than the screen, with the KB on and a wide answer", async ({ page }) => {
  const long = "x".repeat(160);
  await mockServer(page, {
    kb: [{ title: "Edge", text: "Edge AI.", url: "https://tr.wikipedia.org/wiki/Edge" }],
    reply: ["| Özellik | Bulut | Edge |\n|---|---|---|\n| Gizlilik | Veri dışarı çıkar | Veri cihazda kalır |\n\n```\n" + long + "\n```\n" + long],
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await open(page);
  await expect(page.locator("#kb-toggle")).toBeVisible();
  const widest = () => page.evaluate(() => document.documentElement.scrollWidth);
  expect(await widest()).toBeLessThanOrEqual(390);
  const input = page.getByRole("textbox", { name: "Mesaj" });
  await input.fill("Edge AI nedir? " + long);
  await input.press("Enter");
  await expect(page.locator(".answer table")).toBeVisible();
  await expect(page.locator(".turn.live")).toHaveCount(0);
  expect(await widest()).toBeLessThanOrEqual(390);
  await page.locator("#open-settings").click();
  expect(await widest()).toBeLessThanOrEqual(390);
});

test("conversation survives a reload", async ({ page }) => {
  await mockServer(page, { reply: ["Kalıcı cevap"] });
  await open(page);
  const input = page.getByRole("textbox", { name: "Mesaj" });
  await input.fill("hatırla");
  await input.press("Enter");
  await expect(page.getByRole("button", { name: "Kopyala" })).toBeVisible();
  await page.reload();
  await expect(page.locator(".user")).toHaveText("hatırla");
  await expect(page.locator(".answer")).toHaveText("Kalıcı cevap");
  await expect(page.locator(".trace .tick")).toHaveCount(1);
  await expect(page.locator(".stats")).toContainText("Hız6,8 token/sn");
});

test("regenerate replaces only the last answer", async ({ page }) => {
  const requests = await mockServer(page, { reply: (n) => [`Cevap ${n}`] });
  await open(page);
  const input = page.getByRole("textbox", { name: "Mesaj" });
  await input.fill("soru");
  await input.press("Enter");
  await expect(page.locator(".answer")).toHaveText("Cevap 1");
  await page.getByRole("button", { name: "Yeniden üret" }).click();
  await expect(page.locator(".answer")).toHaveText("Cevap 2");
  await expect(page.locator(".user")).toHaveCount(1);
  const last = requests[1].messages.map((m) => m.role);
  expect(last).toEqual(["system", "user"]);
});

test("Escape stops a running reply", async ({ page }) => {
  await mockServer(page);
  await page.route(`${SERVER}/v1/chat/completions`, () => new Promise(() => {}));
  await open(page);
  const input = page.getByRole("textbox", { name: "Mesaj" });
  await input.fill("uzun cevap");
  await input.press("Enter");
  await expect(page.locator("#send")).toHaveText("Durdur");
  await page.keyboard.press("Escape");
  await expect(page.locator(".answer").last()).toContainText("Durduruldu.");
});

test("an old saved default prompt is replaced by the current default", async ({ page }) => {
  const requests = await mockServer(page);
  await open(page, { system: "Kısa ve doğru cevap ver. Cevabı yalnızca kullanıcının yazdığı dilde yaz." });
  await expect(page.locator("#dot")).toHaveClass(/ok/);
  const input = page.getByRole("textbox", { name: "Mesaj" });
  await input.fill("Selam");
  await input.press("Enter");
  await expect(page.locator(".answer")).toHaveText("Merhaba!");
  expect(requests[0].messages[0].content).toContain("T3 Gemstone LLM");
});

test("a custom system prompt is kept as written", async ({ page }) => {
  const requests = await mockServer(page);
  await open(page, { system: "Korsan gibi konuş." });
  await expect(page.locator("#dot")).toHaveClass(/ok/);
  const input = page.getByRole("textbox", { name: "Mesaj" });
  await input.fill("Selam");
  await input.press("Enter");
  await expect(page.locator(".answer")).toHaveText("Merhaba!");
  expect(requests[0].messages[0]).toEqual({ role: "system", content: "Korsan gibi konuş." });
});

test("{model} in the system prompt becomes the served model name", async ({ page }) => {
  const requests = await mockServer(page);
  await open(page, { system: "Modelin {model}." });
  await expect(page.locator("#dot")).toHaveClass(/ok/);
  const input = page.getByRole("textbox", { name: "Mesaj" });
  await input.fill("Selam");
  await input.press("Enter");
  await expect(page.locator(".answer")).toHaveText("Merhaba!");
  expect(requests[0].messages[0].content).toBe("Modelin Qwen3-0.6B-Q4_0.");
});

test("a long history is trimmed from the oldest turn, then kept stable", async ({ page }) => {
  const long = "x".repeat(1000);
  const saved = [];
  for (let i = 1; i <= 3; i++) {
    saved.push({ role: "user", content: `soru ${i} ${long}` });
    saved.push({ role: "assistant", content: `cevap ${i} ${long}` });
  }
  await page.addInitScript((h) => {
    if (!localStorage.getItem("t3llm.chat")) localStorage.setItem("t3llm.chat", JSON.stringify(h));
  }, saved);
  const requests = await mockServer(page, { reply: (n) => [`yeni ${n}`] });
  await open(page);
  const input = page.getByRole("textbox", { name: "Mesaj" });

  await input.fill("dördüncü");
  await input.press("Enter");
  await expect(page.locator(".answer").last()).toHaveText("yeni 1");
  const first = requests[0].messages.filter((m) => m.role !== "system");
  expect(first[0].role).toBe("user");
  expect(first[0].content.startsWith("soru 3")).toBe(true);
  expect(first.at(-1).content).toBe("dördüncü");

  await input.fill("beşinci");
  await input.press("Enter");
  await expect(page.locator(".answer").last()).toHaveText("yeni 2");
  const second = requests[1].messages.filter((m) => m.role !== "system");
  expect(second[0].content.startsWith("soru 3")).toBe(true);
  expect(second.slice(0, first.length)).toEqual([...first.slice(0, -1), first.at(-1)]);
  await expect(page.locator(".user")).toHaveCount(5);
});

test.describe("Wikipedia knowledge base", () => {
  async function askAmpul(page) {
    const input = page.getByRole("textbox", { name: "Mesaj" });
    await input.fill("Ampulü kim icat etti?");
    await input.press("Enter");
  }

  test("the toggle is off and disabled when the knowledge base is unreachable", async ({ page }) => {
    const requests = await mockServer(page);
    await open(page);
    const toggle = page.getByRole("button", { name: "Vikipedi" });
    await expect(toggle).toBeDisabled();
    await expect(toggle).toHaveAttribute("aria-pressed", "false");
    await askAmpul(page);
    await expect(page.locator(".answer")).toHaveText("Merhaba!");
    expect(requests.kb).toEqual([]);
    expect(requests[0].messages.at(-1).content).toBe("Ampulü kim icat etti?");
  });

  test("answers are grounded in the found articles and cite them", async ({ page }) => {
    const requests = await mockServer(page, { kb: AMPUL, reply: (n) => [n === 1 ? "Thomas Edison." : "Ankara."] });
    await open(page);
    await expect(page.getByRole("button", { name: "Vikipedi" })).toHaveAttribute("aria-pressed", "true");
    await askAmpul(page);

    const answer = page.locator(".answer").last();
    await expect(answer).toContainText("Thomas Edison.");
    await expect(answer.locator(".sources")).toHaveText("Kaynak: Ampul, Thomas Edison (Vikipedi)");
    await expect(answer.getByRole("link", { name: "Ampul" })).toHaveAttribute("href", "https://tr.wikipedia.org/wiki/Ampul");
    await expect(page.locator(".stats").last()).toContainText("Arama");

    expect(requests.kb).toEqual(["Ampulü kim icat etti?"]);
    const sent = requests[0].messages.at(-1).content;
    expect(sent.startsWith("Bilgi:\nAmpul: Ampul, Thomas Edison'un 1879'da")).toBe(true);
    expect(sent).toContain("\n\nThomas Edison: Thomas Alva Edison");
    expect(sent).toContain("Bu bilgiye dayanarak soruyu kendi cümlelerinle");
    expect(sent.endsWith("Soru: Ampulü kim icat etti?")).toBe(true);

    // The history keeps the plain question; only the newest turn carries the articles.
    const input = page.getByRole("textbox", { name: "Mesaj" });
    await input.fill("Türkiye'nin başkenti?");
    await input.press("Enter");
    await expect(page.locator(".answer").last()).toContainText("Ankara.");
    const second = requests[1].messages;
    expect(second.find((m) => m.role === "user").content).toBe("Ampulü kim icat etti?");
    expect(second.at(-1).content).toContain("Soru: Türkiye'nin başkenti?");

    await page.reload();
    await expect(page.locator(".sources").first()).toHaveText("Kaynak: Ampul, Thomas Edison (Vikipedi)");
  });

  test("turning the toggle off sends the plain question and is remembered", async ({ page }) => {
    const requests = await mockServer(page, { kb: AMPUL });
    await open(page);
    const toggle = page.getByRole("button", { name: "Vikipedi" });
    await expect(toggle).toHaveAttribute("aria-pressed", "true");
    await toggle.click();
    await expect(toggle).toHaveAttribute("aria-pressed", "false");
    await askAmpul(page);
    await expect(page.locator(".answer")).toHaveText("Merhaba!");
    expect(requests.kb).toEqual([]);
    expect(requests[0].messages.at(-1).content).toBe("Ampulü kim icat etti?");
    await page.reload();
    await expect(page.getByRole("button", { name: "Vikipedi" })).toHaveAttribute("aria-pressed", "false");
  });

  test("no matching article says so and asks the plain question", async ({ page }) => {
    const requests = await mockServer(page, { kb: [] });
    await open(page);
    await expect(page.getByRole("button", { name: "Vikipedi" })).toHaveAttribute("aria-pressed", "true");
    await askAmpul(page);
    await expect(page.locator(".sources")).toHaveText(/ilgili madde bulunamadı/);
    expect(requests[0].messages.at(-1).content).toBe("Ampulü kim icat etti?");
  });

  test("small talk is not looked up and shows no source line", async ({ page }) => {
    const requests = await mockServer(page, { kb: "smalltalk" });
    await open(page);
    await expect(page.getByRole("button", { name: "Vikipedi" })).toHaveAttribute("aria-pressed", "true");
    const input = page.getByRole("textbox", { name: "Mesaj" });
    await input.fill("Selam");
    await input.press("Enter");
    await expect(page.locator(".answer")).toHaveText("Merhaba!");
    await expect(page.locator(".sources")).toHaveCount(0);
    await expect(page.locator(".stats")).not.toContainText("Arama");
    expect(requests[0].messages.at(-1).content).toBe("Selam");
  });

  test("a failing search still answers, with a note", async ({ page }) => {
    const requests = await mockServer(page, { kb: "error" });
    await open(page);
    await expect(page.getByRole("button", { name: "Vikipedi" })).toHaveAttribute("aria-pressed", "true");
    await askAmpul(page);
    await expect(page.locator(".answer")).toContainText("Merhaba!");
    await expect(page.locator(".note")).toHaveText("Vikipedi'ye ulaşılamadı; cevap modelin kendi bilgisinden.");
    expect(requests[0].messages.at(-1).content).toBe("Ampulü kim icat etti?");
  });

  test("a custom knowledge base address is used", async ({ page }) => {
    const requests = await mockServer(page);
    const seen = [];
    await page.route("http://kb.other.test/**", (route) => {
      const url = new URL(route.request().url());
      if (url.pathname === "/health") return route.fulfill({ json: { status: "ok" } });
      seen.push(url.searchParams.get("q"));
      return route.fulfill({ json: { results: AMPUL.slice(0, 1), ms: 1 } });
    });
    await open(page, { kbServer: "http://kb.other.test/" });
    await expect(page.getByRole("button", { name: "Vikipedi" })).toHaveAttribute("aria-pressed", "true");
    await askAmpul(page);
    await expect(page.locator(".sources")).toHaveText("Kaynak: Ampul (Vikipedi)");
    expect(seen).toEqual(["Ampulü kim icat etti?"]);
    expect(requests.kb).toEqual([]);
  });
});
