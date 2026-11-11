// Telegram Web App integration
class TelegramIntegration {
    constructor() {
        this.telegram = window.Telegram?.WebApp;
        this.initialized = false;
        this.user = null;
    }

    init() {
        if (!this.telegram) {
            console.log('Telegram Web App not available');
            return false;
        }

        // Initialize Telegram Web App
        this.telegram.ready();
        this.telegram.expand();

        // Get user data
        this.user = this.telegram.initDataUnsafe?.user;
        this.initialized = true;

        console.log('Telegram Web App initialized', this.user);

        // If user is available, try to authenticate
        if (this.user) {
            this.authenticateWithTelegram();
        }

        return true;
    }

    authenticateWithTelegram() {
        const initData = this.telegram.initData;

        fetch('/api/telegram/auth', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': getCSRFToken()
            },
            body: JSON.stringify({
                initData: initData,
                user: this.user
            })
        })
        .then(response => response.json())
        .then(data => {
            if (data.success) {
                console.log('Telegram authentication successful');
                this.onAuthenticationSuccess(data.user);
            } else {
                console.log('Telegram authentication failed:', data.message);
                if (data.need_registration) {
                    this.showRegistrationPrompt();
                }
            }
        })
        .catch(error => {
            console.error('Telegram authentication error:', error);
        });
    }

    onAuthenticationSuccess(userData) {
        // Update UI to show user is logged in
        if (typeof updateUserInterface === 'function') {
            updateUserInterface(userData);
        }

        // Update Telegram linking status if needed
        if (typeof updateTelegramStatus === 'function') {
            updateTelegramStatus(true, this.user.username);
        }
    }

    showRegistrationPrompt() {
        // Show message that user needs to register first
        const alertDiv = document.createElement('div');
        alertDiv.className = 'alert alert-warning alert-dismissible fade show';
        alertDiv.innerHTML = `
            <strong>Аккаунт не найден!</strong>
            Пожалуйста, зарегистрируйтесь через сайт, затем привяжите Telegram.
            <button type="button" class="btn-close" data-bs-dismiss="alert"></button>
        `;
        document.querySelector('.container').prepend(alertDiv);
    }

    // Method to link existing account with Telegram
    linkAccount() {
        if (!this.initialized || !this.user) {
            alert('Telegram не инициализирован');
            return;
        }

        fetch('/api/link-telegram', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': getCSRFToken()
            },
            body: JSON.stringify({
                telegram_id: this.user.id,
                telegram_username: this.user.username,
                first_name: this.user.first_name,
                last_name: this.user.last_name
            })
        })
        .then(response => response.json())
        .then(data => {
            if (data.success) {
                this.showSuccessMessage('Telegram аккаунт успешно привязан!');
                if (typeof updateTelegramStatus === 'function') {
                    updateTelegramStatus(true, this.user.username);
                }
            } else {
                this.showErrorMessage('Ошибка при привязке: ' + data.message);
            }
        })
        .catch(error => {
            console.error('Error linking Telegram:', error);
            this.showErrorMessage('Ошибка при привязке аккаунта');
        });
    }

    showSuccessMessage(message) {
        this.showMessage(message, 'success');
    }

    showErrorMessage(message) {
        this.showMessage(message, 'danger');
    }

    showMessage(message, type) {
        const alertDiv = document.createElement('div');
        alertDiv.className = `alert alert-${type} alert-dismissible fade show`;
        alertDiv.innerHTML = `
            ${message}
            <button type="button" class="btn-close" data-bs-dismiss="alert"></button>
        `;
        document.querySelector('.container').prepend(alertDiv);

        // Auto remove after 5 seconds
        setTimeout(() => {
            if (alertDiv.parentNode) {
                alertDiv.remove();
            }
        }, 5000);
    }
}

// Utility function to get CSRF token
function getCSRFToken() {
    return document.querySelector('meta[name="csrf-token"]')?.getAttribute('content') ||
           document.querySelector('input[name="csrf_token"]')?.value;
}

// Initialize Telegram integration when available
document.addEventListener('DOMContentLoaded', function() {
    window.telegramIntegration = new TelegramIntegration();

    // Check if we're in Telegram context
    if (window.Telegram?.WebApp) {
        window.telegramIntegration.init();
    }

    // Add Telegram link button handler
    const linkTelegramBtn = document.getElementById('linkTelegramBtn');
    if (linkTelegramBtn) {
        linkTelegramBtn.addEventListener('click', function() {
            if (window.telegramIntegration && window.telegramIntegration.initialized) {
                window.telegramIntegration.linkAccount();
            } else {
                alert('Откройте приложение через Telegram для привязки аккаунта');
            }
        });
    }
});

// Global function to update Telegram status in UI
function updateTelegramStatus(linked, username = '') {
    const telegramElement = document.querySelector('.info-item:last-child span');
    if (telegramElement) {
        if (linked) {
            telegramElement.innerHTML = `
                <span class="status-badge status-linked">
                    <i class="fas fa-check"></i> Привязан
                </span>
                ${username}
            `;
            // Remove link button
            const linkBtn = document.getElementById('linkTelegramBtn');
            if (linkBtn) linkBtn.remove();
        }
    }
}