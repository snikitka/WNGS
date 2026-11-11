// static/js/api.js — единый API-клиент сайта «Крылья».
//
// Раньше клиент был настроен на внешний https://api.wngs.by с Bearer-токенами
// и не подключался ни разу. Теперь работаем в том же origin, что и Flask:
// авторизация — cookie-сессия, защита CSRF — заголовок X-CSRFToken
// (мета-тег csrf-token в base.html, см. также getCSRFToken() ниже).
//
// Подключение (ES-модуль, deferred):
//   <script type="module" src="{{ url_for('static', filename='js/api.js') }}"></script>
// После загрузки доступно и глобальное окно: window.WingsAPI

const API_BASE = '';  // same-origin: '/api/...' уходит на текущий домен

/** CSRF-токен из <meta name="csrf-token"> (его рендерит base.html). */
export function getCSRFToken() {
    return document.querySelector('meta[name="csrf-token"]')?.getAttribute('content') || '';
}

// --- совместимость со старым API (Bearer) -------------------------------
// Токенов больше нет: храним только кэш профиля, чтобы не дёргать /auth/me.
export function setToken(token) {
    if (token) {
        sessionStorage.setItem('access_token', token);
    } else {
        sessionStorage.removeItem('access_token');
        sessionStorage.removeItem('user');
    }
}

export function getToken() {
    return sessionStorage.getItem('access_token');
}
// -------------------------------------------------------------------------

/**
 * Базовый запрос к API.
 * @param {string} endpoint  например '/api/user/profile'
 * @param {object} options   опции fetch + расширенные:
 *   redirectOn401 {boolean} редиректить на /login при 401 (по умолчанию true)
 *   raw           {boolean} вернуть Response вместо распарсенного JSON
 */
export async function apiRequest(endpoint, options = {}) {
    const { redirectOn401 = true, raw = false, ...fetchOptions } = options;

    const headers = { ...(fetchOptions.headers || {}) };
    const method = (fetchOptions.method || 'GET').toUpperCase();

    // JSON по умолчанию, но не навязываем его FormData (boundary сам)
    const isFormData = fetchOptions.body instanceof FormData;
    if (!isFormData && fetchOptions.body !== undefined && !headers['Content-Type']) {
        headers['Content-Type'] = 'application/json';
    }
    if (method !== 'GET' && method !== 'HEAD' && !headers['X-CSRFToken']) {
        headers['X-CSRFToken'] = getCSRFToken();
    }

    let response;
    try {
        response = await fetch(API_BASE + endpoint, {
            ...fetchOptions,
            headers,
            credentials: 'same-origin'
        });
    } catch (e) {
        throw new Error('Ошибка сети. Проверьте подключение.');
    }

    if (raw) return response;

    if (response.status === 401) {
        sessionStorage.removeItem('user');
        if (redirectOn401 && !window.location.pathname.includes('/login')) {
            const next = encodeURIComponent(window.location.pathname + window.location.search);
            window.location.href = `/login?next=${next}`;
        }
        const err = new Error('Требуется вход');
        err.status = 401;
        throw err;
    }

    if (response.status === 204) return null;

    let data = null;
    try {
        data = await response.json();
    } catch (e) {
        // Не JSON (например, HTML-страница ошибки) — отдаём как есть
        data = null;
    }

    if (!response.ok) {
        const err = new Error(
            (data && (data.message || data.detail || data.error)) ||
            `Ошибка ${response.status}`
        );
        err.status = response.status;
        err.data = data;
        throw err;
    }
    return data;
}

export function apiGet(endpoint, params = {}, options = {}) {
    const query = new URLSearchParams(params).toString();
    const url = query ? `${endpoint}?${query}` : endpoint;
    return apiRequest(url, { ...options, method: 'GET' });
}

export async function apiPost(endpoint, body, options = {}) {
    return apiRequest(endpoint, {
        ...options,
        method: 'POST',
        body: body instanceof FormData ? body : JSON.stringify(body ?? {})
    });
}

export function apiPut(endpoint, body, options = {}) {
    return apiRequest(endpoint, { ...options, method: 'PUT', body: JSON.stringify(body ?? {}) });
}

export function apiDelete(endpoint, options = {}) {
    return apiRequest(endpoint, { ...options, method: 'DELETE' });
}

/** Текущий пользователь (GET /api/auth/me), кэш в sessionStorage. */
export async function getCurrentUser({ force = false } = {}) {
    if (!force) {
        const cached = sessionStorage.getItem('user');
        if (cached) {
            try { return JSON.parse(cached); } catch (e) { /* битый кэш */ }
        }
    }
    try {
        const userData = await apiGet('/api/auth/me', {}, { redirectOn401: false });
        sessionStorage.setItem('user', JSON.stringify(userData));
        return userData;
    } catch (e) {
        sessionStorage.removeItem('user');
        return null;
    }
}

/** Выход: POST /api/auth/logout + очистка кэша. */
export async function logout() {
    try {
        await apiPost('/api/auth/logout', {}, { redirectOn401: false });
    } finally {
        sessionStorage.removeItem('user');
        sessionStorage.removeItem('access_token');
    }
}

// --- вспомогательные UI-утилиты -----------------------------------------
// Чтобы не писать свой showToast/getCSRFToken в каждой странице.

/**
 * Показать уведомление. type: success | error | warning | info
 * (поддерживается и Bootstrap-совместимое 'danger')
 */
export function showToast(message, type = 'info') {
    const bootstrapType = type === 'danger' ? 'error' : type;

    let container = document.getElementById('wings-toast-container');
    if (!container) {
        container = document.createElement('div');
        container.id = 'wings-toast-container';
        container.style.cssText =
            'position:fixed;top:16px;right:16px;z-index:9999;display:flex;' +
            'flex-direction:column;gap:8px;max-width:340px;';
        document.body.appendChild(container);
    }

    const colors = {
        success: '#16a34a',
        error: '#dc2626',
        warning: '#d97706',
        info: '#2563eb'
    };

    const toast = document.createElement('div');
    toast.textContent = message;
    toast.style.cssText = `
        background:${colors[bootstrapType] || colors.info};color:#fff;
        padding:10px 14px;border-radius:10px;font-size:14px;line-height:1.4;
        box-shadow:0 6px 18px rgba(0,0,0,.18);opacity:0;transform:translateX(12px);
        transition:opacity .25s, transform .25s;`;
    container.appendChild(toast);

    requestAnimationFrame(() => {
        toast.style.opacity = '1';
        toast.style.transform = 'translateX(0)';
    });

    setTimeout(() => {
        toast.style.opacity = '0';
        toast.style.transform = 'translateX(12px)';
        setTimeout(() => toast.remove(), 300);
    }, 4000);
}

// Глобальный доступ для обычных (не-модульных) скриптов в шаблонах
if (typeof window !== 'undefined') {
    window.WingsAPI = {
        apiRequest, apiGet, apiPost, apiPut, apiDelete,
        getCSRFToken, showToast, getCurrentUser, logout,
        setToken, getToken
    };
}
