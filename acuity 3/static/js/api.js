(function () {
  let csrfToken = "";

  async function request(path, options = {}) {
    const method = options.method || "GET";
    const headers = {
      Accept: "application/json",
      ...(options.headers || {}),
    };
    const init = {
      method,
      headers,
      credentials: "same-origin",
    };
    if (options.body !== undefined) {
      headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(options.body);
    }
    if (method !== "GET" && csrfToken) {
      headers["X-CSRF-Token"] = csrfToken;
    }

    const response = await fetch(path, init);
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw new Error(data.error || "Request failed");
    }
    if (data.csrfToken) {
      csrfToken = data.csrfToken;
    }
    return data;
  }

  function query(params) {
    const search = new URLSearchParams();
    Object.entries(params || {}).forEach(([key, value]) => {
      if (value !== undefined && value !== null) {
        search.set(key, value);
      }
    });
    const text = search.toString();
    return text ? `?${text}` : "";
  }

  window.AcuityApi = {
    login(payload) {
      return request("/api/auth/login", { method: "POST", body: payload });
    },
    signup(payload) {
      return request("/api/auth/signup", { method: "POST", body: payload });
    },
    logout() {
      return request("/api/auth/logout", { method: "POST", body: {} });
    },
    me() {
      return request("/api/auth/me");
    },
    dashboard() {
      return request("/api/dashboard");
    },
    products() {
      return request("/api/products");
    },
    goodsTypes() {
      return request("/api/goods/types");
    },
    goods() {
      return request("/api/goods");
    },
    createGoods(payload) {
      return request("/api/goods", { method: "POST", body: payload });
    },
    addCompetitor(payload) {
      return request("/api/goods/competitors", { method: "POST", body: payload });
    },
    recommendations(params) {
      return request(`/api/recommendations${query(params)}`);
    },
    simulate(payload) {
      return request("/api/simulations", { method: "POST", body: payload });
    },
    feedback(payload) {
      return request("/api/feedback", { method: "POST", body: payload });
    },
    audit() {
      return request("/api/audit");
    },
  };
})();
