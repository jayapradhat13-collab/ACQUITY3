(function () {
  const state = {
    user: null,
    dashboard: null,
    products: [],
    recommendations: [],
    goodsTypes: [],
    goods: [],
    selectedProductId: null,
    strategy: "balanced",
    riskTolerance: 0.45,
  };

  const $ = (selector) => document.querySelector(selector);
  const $$ = (selector) => Array.from(document.querySelectorAll(selector));

  function money(value) {
    return Number(value || 0).toLocaleString(undefined, {
      style: "currency",
      currency: "USD",
      maximumFractionDigits: 2,
    });
  }

  function pct(value) {
    return `${Math.round(Number(value || 0) * 100)}%`;
  }

  function toast(message) {
    const el = $("#toast");
    el.textContent = message;
    el.classList.add("is-visible");
    clearTimeout(toast.timer);
    toast.timer = setTimeout(() => el.classList.remove("is-visible"), 2800);
  }

  function showLogin(message = "") {
    $("#loginView").classList.remove("is-hidden");
    $("#appShell").classList.add("is-hidden");
    $("#loginMessage").textContent = message;
    $("#signupMessage").textContent = "";
  }

  function showApp() {
    $("#loginView").classList.add("is-hidden");
    $("#appShell").classList.remove("is-hidden");
    $("#userLabel").textContent = state.user ? state.user.fullName : "Decision Command";
  }

  async function loadAll() {
    $("#lastUpdated").textContent = "Updating...";
    const [dashboard, products, recommendationData, goodsTypeData, goodsData] = await Promise.all([
      AcuityApi.dashboard(),
      AcuityApi.products(),
      AcuityApi.recommendations({
        riskTolerance: state.riskTolerance,
        strategy: state.strategy,
      }),
      AcuityApi.goodsTypes(),
      AcuityApi.goods(),
    ]);
    state.dashboard = dashboard;
    state.products = products.products;
    state.recommendations = recommendationData.recommendations;
    state.goodsTypes = goodsTypeData.types;
    state.goods = goodsData.goods;
    state.selectedProductId = state.selectedProductId || state.recommendations[0]?.productId || null;
    renderAll();
    $("#lastUpdated").textContent = `Updated ${new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}`;
  }

  function renderAll() {
    renderKpis();
    renderCharts();
    renderRecommendations();
    renderProducts();
    renderFeedbackProducts();
    renderSelectedProduct();
    renderGoodsTypes();
    renderGoodsCards();
  }

  function renderKpis() {
    const kpis = state.dashboard?.kpis || {};
    const items = [
      ["Profit margin", pct(kpis.profitMargin), kpis.profitMargin],
      ["Forecast accuracy", pct(kpis.forecastAccuracy), kpis.forecastAccuracy],
      ["Inventory efficiency", pct(kpis.inventoryEfficiency), kpis.inventoryEfficiency],
      ["Service level", pct(kpis.serviceLevel), kpis.serviceLevel],
    ];
    $("#kpiGrid").innerHTML = items
      .map(
        ([label, value, meter]) => `
          <article class="kpi-card">
            <span>${label}</span>
            <strong>${value}</strong>
            <div class="meter"><i data-meter="${Math.max(4, Number(meter || 0) * 100)}"></i></div>
          </article>
        `,
      )
      .join("");
    $$("#kpiGrid [data-meter]").forEach((bar) => {
      bar.style.width = `${bar.dataset.meter}%`;
    });
  }

  function renderCharts() {
    AcuityCharts.drawLine($("#demandChart"), state.dashboard?.demandSeries || []);
    AcuityCharts.drawBars($("#inventoryChart"), state.dashboard?.inventoryHealth || []);
  }

  function riskClass(value) {
    if (value < 0.34) return "risk-low";
    if (value < 0.62) return "risk-med";
    return "risk-high";
  }

  function renderRecommendations() {
    $("#decisionCount").textContent = `${state.recommendations.length} SKUs`;
    $("#recommendationRows").innerHTML = state.recommendations
      .map(
        (item) => `
          <tr data-product-id="${item.productId}">
            <td><span class="sku">${item.sku}</span></td>
            <td>${item.name}</td>
            <td><span class="pill">${money(item.price)}</span></td>
            <td>${item.replenishmentQty.toLocaleString()}</td>
            <td>${Number(item.expectedDemand).toLocaleString()}</td>
            <td>${money(item.expectedProfit)}</td>
            <td>${pct(item.confidence)}</td>
            <td class="${riskClass(item.riskScore)}">${pct(item.riskScore)}</td>
          </tr>
        `,
      )
      .join("");
    $$("#recommendationRows tr").forEach((row) => {
      row.addEventListener("click", () => {
        state.selectedProductId = Number(row.dataset.productId);
        switchView("productsView");
        renderProducts();
        renderSelectedProduct();
      });
    });
  }

  function recommendationFor(productId) {
    return state.recommendations.find((item) => item.productId === productId);
  }

  function renderProducts() {
    $("#productGrid").innerHTML = state.products
      .map((product) => {
        const rec = recommendationFor(product.id);
        const active = product.id === state.selectedProductId ? " is-active" : "";
        return `
          <article class="product-card${active}">
            <div class="product-title">
              <div>
                <span class="sku">${product.sku}</span>
                <strong>${product.name}</strong>
              </div>
              <span class="pill">${product.category}</span>
            </div>
            <div class="stats">
              <div><span>Price</span><strong>${rec ? money(rec.price) : "-"}</strong></div>
              <div><span>Profit</span><strong>${rec ? money(rec.expectedProfit) : "-"}</strong></div>
              <div><span>On hand</span><strong>${product.inventory.onHand.toLocaleString()}</strong></div>
              <div><span>Service</span><strong>${pct(product.targetServiceLevel)}</strong></div>
            </div>
            <button class="ghost-action" type="button" data-product-id="${product.id}">Inspect SKU</button>
          </article>
        `;
      })
      .join("");
    $$("#productGrid button").forEach((button) => {
      button.addEventListener("click", () => {
        state.selectedProductId = Number(button.dataset.productId);
        renderProducts();
        renderSelectedProduct();
      });
    });
  }

  function renderSelectedProduct() {
    const rec = recommendationFor(state.selectedProductId);
    if (!rec) {
      $("#selectedProductTitle").textContent = "Select a SKU";
      $("#selectedProductMeta").textContent = "Price curve";
      $("#decisionExplanation").textContent = "";
      AcuityCharts.drawPriceCurve($("#priceCurveChart"), []);
      return;
    }
    $("#selectedProductTitle").textContent = `${rec.sku} ${rec.name}`;
    $("#selectedProductMeta").textContent = `${money(rec.price)} target`;
    $("#decisionExplanation").textContent = rec.explanation;
    AcuityCharts.drawPriceCurve($("#priceCurveChart"), rec.priceCurve);
  }

  function renderGoodsTypes() {
    const options = state.goodsTypes
      .map((type) => `<option value="${type.id}" data-requires-expiry="${type.requiresExpiry}">${type.name}</option>`)
      .join("");
    $("#goodsTypeSelect").innerHTML = options;
    $("#goodsTypeGuide").innerHTML = state.goodsTypes
      .map(
        (type) => `
          <article class="guide-item">
            <strong>${type.name}</strong>
            <p>${type.description}</p>
            <p>Shelf-life default: ${type.defaultShelfLifeDays} days. Markdown starts near ${pct(type.markdownStartRatio)} freshness.</p>
          </article>
        `,
      )
      .join("");
    updateExpiryRequirement();
  }

  function renderGoodsCards() {
    $("#goodsCount").textContent = `${state.goods.length} goods`;
    $("#competitorGoodsSelect").innerHTML = state.goods
      .map((item) => `<option value="${item.id}">${item.sku} - ${item.name}</option>`)
      .join("");

    if (!state.goods.length) {
      $("#goodsCards").innerHTML = `
        <article class="goods-card">
          <div class="goods-card-header">
            <div>
              <span class="sku">NO GOODS YET</span>
              <strong>Add your first item batch</strong>
            </div>
          </div>
          <p class="explanation">Enter cost, current price, market price, manufacturing date, and expiry or freshness details. ACUITY will calculate a market-aware price that stays above your loss floor.</p>
        </article>
      `;
      return;
    }

    $("#goodsCards").innerHTML = state.goods
      .map((item) => {
        const pricing = item.pricing;
        const freshness = Math.max(0, Math.min(1, pricing.freshnessScore || 0));
        const competitors = item.competitors.length
          ? item.competitors
              .map((competitor) => `<span class="competitor-chip">${competitor.companyName}: ${money(competitor.price)}</span>`)
              .join("")
          : `<span class="competitor-chip">No company benchmarks yet</span>`;
        const expiry = item.expiryDate ? `${item.expiryDate} (${pricing.daysToExpiry} days)` : "Not expiry-driven";
        return `
          <article class="goods-card">
            <div class="goods-card-header">
              <div>
                <span class="sku">${item.sku}</span>
                <strong>${item.name}</strong>
              </div>
              <span class="pill">${item.goodsType.name}</span>
            </div>
            <div class="price-callout">
              <div>
                <span>Recommended rate</span>
                <strong>${money(pricing.recommendedPrice)}</strong>
              </div>
              <span>${pricing.actionLabel}</span>
            </div>
            <div>
              <div class="freshness-meter"><i data-freshness="${freshness * 100}"></i></div>
            </div>
            <div class="comparison-list">
              <div><span>Market price</span><strong>${money(pricing.effectiveMarketPrice)}</strong></div>
              <div><span>Current price</span><strong>${money(item.currentPrice)}</strong></div>
              <div><span>Loss floor</span><strong>${money(pricing.floorPrice)}</strong></div>
              <div><span>Gross margin</span><strong>${pct(pricing.grossMargin)}</strong></div>
              <div><span>Freshness</span><strong>${pct(freshness)}</strong></div>
              <div><span>Expiry</span><strong>${expiry}</strong></div>
            </div>
            <div class="competitors">${competitors}</div>
            <p class="explanation">${pricing.explanation}</p>
            ${pricing.lossShieldActive ? `<span class="competitor-chip loss-chip">Loss shield active</span>` : ""}
          </article>
        `;
      })
      .join("");
    $$("#goodsCards [data-freshness]").forEach((bar) => {
      bar.style.width = `${bar.dataset.freshness}%`;
    });
  }

  function renderFeedbackProducts() {
    const options = state.products
      .map((product) => `<option value="${product.id}">${product.sku} - ${product.name}</option>`)
      .join("");
    $("#feedbackProduct").innerHTML = options;
  }

  function switchView(viewId) {
    $$(".view").forEach((view) => view.classList.toggle("is-active", view.id === viewId));
    $$(".nav-item").forEach((item) => item.classList.toggle("is-active", item.dataset.view === viewId));
  }

  function formNumber(form, name) {
    return Number(new FormData(form).get(name));
  }

  function bindScenarioOutputs() {
    $$("#scenarioForm input[type='range']").forEach((input) => {
      const output = $(`[data-output="${input.name}"]`);
      const update = () => {
        const value = Number(input.value);
        output.textContent = input.name === "capacityStress" ? pct(value) : pct(value > 1 ? value / 100 : value);
      };
      input.addEventListener("input", update);
      update();
    });
  }

  function updateExpiryRequirement() {
    const select = $("#goodsTypeSelect");
    const selected = select.options[select.selectedIndex];
    const expiryInput = $("#goodsForm input[name='expiryDate']");
    if (!selected || !expiryInput) return;
    const requiresExpiry = selected.dataset.requiresExpiry === "true";
    expiryInput.required = requiresExpiry;
  }

  function defaultGoodsDates() {
    const today = new Date();
    const todayText = today.toISOString().slice(0, 10);
    const expiry = new Date(today);
    expiry.setDate(expiry.getDate() + 7);
    const mfgInput = $("#goodsForm input[name='manufacturingDate']");
    const expiryInput = $("#goodsForm input[name='expiryDate']");
    if (mfgInput && !mfgInput.value) mfgInput.value = todayText;
    if (expiryInput && !expiryInput.value) expiryInput.value = expiry.toISOString().slice(0, 10);
  }

  function goodsPayload(formElement) {
    const form = new FormData(formElement);
    const competitors = [1, 2, 3]
      .map((index) => ({
        companyName: form.get(`competitorName${index}`),
        price: Number(form.get(`competitorPrice${index}`)),
      }))
      .filter((item) => item.companyName && item.price > 0);
    return {
      goodsTypeId: Number(form.get("goodsTypeId")),
      sku: form.get("sku"),
      name: form.get("name"),
      categoryName: form.get("categoryName"),
      unitCost: Number(form.get("unitCost")),
      currentPrice: Number(form.get("currentPrice")),
      marketPrice: Number(form.get("marketPrice")),
      quantity: Number(form.get("quantity")),
      minMargin: Number(form.get("minMargin")),
      manufacturingDate: form.get("manufacturingDate"),
      expiryDate: form.get("expiryDate"),
      storageNote: form.get("storageNote"),
      competitors,
    };
  }

  function renderScenario(result) {
    $("#scenarioMeta").textContent = result ? `Scenario ${result.simulationId}` : "Awaiting run";
    $("#scenarioSummary").innerHTML = result
      ? `
        <div><span>Total profit</span><strong>${money(result.totalProfit)}</strong></div>
        <div><span>Average risk</span><strong>${pct(result.averageRisk)}</strong></div>
      `
      : "";
    $("#scenarioRows").innerHTML = result
      ? result.items
          .map(
            (item) => `
              <tr>
                <td><span class="sku">${item.sku}</span></td>
                <td>${money(item.price)}</td>
                <td>${item.replenishmentQty.toLocaleString()}</td>
                <td>${money(item.expectedProfit)}</td>
                <td class="${riskClass(item.riskScore)}">${pct(item.riskScore)}</td>
              </tr>
            `,
          )
          .join("")
      : "";
  }

  async function loadAudit() {
    const data = await AcuityApi.audit();
    $("#auditRows").innerHTML = data.events
      .map(
        (event) => `
          <tr>
            <td>${new Date(event.createdAt).toLocaleString()}</td>
            <td>${event.actor}</td>
            <td>${event.eventType}</td>
            <td>${event.ipAddress}</td>
            <td>${JSON.stringify(event.metadata)}</td>
          </tr>
        `,
      )
      .join("");
  }

  function bindEvents() {
    $("#authSwitch").addEventListener("click", (event) => {
      const button = event.target.closest("button[data-auth-mode]");
      if (!button) return;
      const mode = button.dataset.authMode;
      $$("#authSwitch button").forEach((item) => item.classList.toggle("is-active", item === button));
      $("#loginForm").classList.toggle("is-hidden", mode !== "login");
      $("#signupForm").classList.toggle("is-hidden", mode !== "signup");
      $("#loginMessage").textContent = "";
      $("#signupMessage").textContent = "";
    });

    $("#loginForm").addEventListener("submit", async (event) => {
      event.preventDefault();
      $("#loginMessage").textContent = "";
      const form = new FormData(event.currentTarget);
      try {
        const data = await AcuityApi.login({
          email: form.get("email"),
          password: form.get("password"),
        });
        state.user = data.user;
        showApp();
        await loadAll();
        toast("Signed in");
      } catch (error) {
        showLogin(error.message);
      }
    });

    $("#signupForm").addEventListener("submit", async (event) => {
      event.preventDefault();
      $("#signupMessage").textContent = "";
      const form = new FormData(event.currentTarget);
      try {
        const data = await AcuityApi.signup({
          fullName: form.get("fullName"),
          email: form.get("email"),
          password: form.get("password"),
        });
        state.user = data.user;
        showApp();
        await loadAll();
        toast("Account created");
      } catch (error) {
        $("#signupMessage").textContent = error.message;
      }
    });

    $("#logoutButton").addEventListener("click", async () => {
      try {
        await AcuityApi.logout();
      } finally {
        state.user = null;
        showLogin();
      }
    });

    $("#refreshButton").addEventListener("click", async () => {
      await loadAll();
      toast("Recommendations refreshed");
    });

    $("#riskTolerance").addEventListener("input", (event) => {
      state.riskTolerance = Number(event.target.value);
      $("#riskValue").textContent = pct(state.riskTolerance);
    });

    $("#riskTolerance").addEventListener("change", async () => {
      await loadAll();
    });

    $("#strategyControl").addEventListener("click", async (event) => {
      const button = event.target.closest("button[data-strategy]");
      if (!button) return;
      state.strategy = button.dataset.strategy;
      $$("#strategyControl button").forEach((item) => item.classList.toggle("is-active", item === button));
      await loadAll();
    });

    $$(".nav-item").forEach((item) => {
      item.addEventListener("click", () => switchView(item.dataset.view));
    });

    $("#scenarioForm").addEventListener("submit", async (event) => {
      event.preventDefault();
      const form = event.currentTarget;
      const data = await AcuityApi.simulate({
        scenarioName: new FormData(form).get("scenarioName"),
        demandShiftPct: formNumber(form, "demandShiftPct"),
        competitorAggression: formNumber(form, "competitorAggression"),
        capacityStress: formNumber(form, "capacityStress"),
        marginFloor: formNumber(form, "marginFloor"),
        riskTolerance: state.riskTolerance,
        strategy: state.strategy,
      });
      renderScenario(data);
      toast("Scenario complete");
    });

    $("#feedbackForm").addEventListener("submit", async (event) => {
      event.preventDefault();
      const formElement = event.currentTarget;
      const form = new FormData(formElement);
      await AcuityApi.feedback({
        productId: Number(form.get("productId")),
        observedPrice: Number(form.get("observedPrice")),
        observedUnits: Number(form.get("observedUnits")),
        competitorPrice: Number(form.get("competitorPrice")),
        notes: form.get("notes"),
      });
      formElement.reset();
      await loadAll();
      toast("Market signal recorded");
    });

    $("#goodsTypeSelect").addEventListener("change", updateExpiryRequirement);

    $("#reloadGoodsButton").addEventListener("click", async () => {
      const data = await AcuityApi.goods();
      state.goods = data.goods;
      renderGoodsCards();
      toast("Goods reloaded");
    });

    $("#goodsForm").addEventListener("submit", async (event) => {
      event.preventDefault();
      const formElement = event.currentTarget;
      const data = await AcuityApi.createGoods(goodsPayload(formElement));
      state.goods = [data.item, ...state.goods.filter((item) => item.id !== data.item.id)];
      renderGoodsCards();
      formElement.reset();
      defaultGoodsDates();
      updateExpiryRequirement();
      toast("Goods priced");
    });

    $("#competitorForm").addEventListener("submit", async (event) => {
      event.preventDefault();
      const formElement = event.currentTarget;
      const form = new FormData(formElement);
      const data = await AcuityApi.addCompetitor({
        goodsId: Number(form.get("goodsId")),
        companyName: form.get("companyName"),
        price: Number(form.get("price")),
      });
      state.goods = state.goods.map((item) => (item.id === data.item.id ? data.item : item));
      renderGoodsCards();
      formElement.reset();
      toast("Competitor benchmark added");
    });

    $("#loadAuditButton").addEventListener("click", async () => {
      await loadAudit();
      toast("Audit trail loaded");
    });

    window.addEventListener("resize", () => {
      if (state.dashboard) {
        renderCharts();
        renderSelectedProduct();
      }
    });
  }

  async function init() {
    bindEvents();
    bindScenarioOutputs();
    defaultGoodsDates();
    $("#riskValue").textContent = pct(state.riskTolerance);
    try {
      const data = await AcuityApi.me();
      if (!data.authenticated) {
        showLogin();
        return;
      }
      state.user = data.user;
      showApp();
      await loadAll();
    } catch (error) {
      showLogin();
    }
  }

  document.addEventListener("DOMContentLoaded", init);
})();
