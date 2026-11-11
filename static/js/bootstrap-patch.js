// Патч для Bootstrap 5 Modal Backdrop
(function() {
    'use strict';

    // Сохраняем оригинальный прототип Modal
    const OriginalModal = bootstrap.Modal;

    // Счетчик открытых модальных окон
    let modalStack = [];

    // Новый конструктор Modal
    function PatchedModal(element, config) {
        const instance = new OriginalModal(element, config);

        // Добавляем ID для отслеживания
        instance._modalId = 'modal-' + Date.now() + '-' + Math.random().toString(36).substr(2, 9);
        instance._backdropId = 'backdrop-' + instance._modalId;

        return instance;
    }

    // Переопределяем методы show/hide
    const originalShow = OriginalModal.prototype.show;
    const originalHide = OriginalModal.prototype.hide;
    const originalDispose = OriginalModal.prototype.dispose;

    // Патчим метод show
    OriginalModal.prototype.show = function() {
        // Добавляем в стек
        modalStack.push(this._modalId);

        // Очищаем старые backdrop
        this._cleanupOldBackdrops();

        // Вызываем оригинальный метод
        return originalShow.call(this);
    };

    // Патчим метод hide
    OriginalModal.prototype.hide = function() {
        // Удаляем из стека
        const index = modalStack.indexOf(this._modalId);
        if (index > -1) {
            modalStack.splice(index, 1);
        }

        // Вызываем оригинальный метод
        const result = originalHide.call(this);

        // Очищаем backdrop если нужно
        setTimeout(() => this._cleanupBackdrops(), 150);

        return result;
    };

    // Патчим метод dispose
    OriginalModal.prototype.dispose = function() {
        // Удаляем из стека
        const index = modalStack.indexOf(this._modalId);
        if (index > -1) {
            modalStack.splice(index, 1);
        }

        // Очищаем backdrop
        this._cleanupBackdrops();

        // Вызываем оригинальный метод
        return originalDispose.call(this);
    };

    // Добавляем методы очистки
    OriginalModal.prototype._cleanupOldBackdrops = function() {
        const backdrops = document.querySelectorAll('.modal-backdrop');

        // Удаляем все backdrop кроме первого
        if (backdrops.length > 1) {
            for (let i = 1; i < backdrops.length; i++) {
                if (backdrops[i].parentNode) {
                    backdrops[i].parentNode.removeChild(backdrops[i]);
                }
            }
        }
    };

    OriginalModal.prototype._cleanupBackdrops = function() {
        // Если нет открытых модальных окон
        if (modalStack.length === 0) {
            const backdrops = document.querySelectorAll('.modal-backdrop');
            backdrops.forEach(backdrop => {
                if (backdrop.parentNode) {
                    backdrop.parentNode.removeChild(backdrop);
                }
            });

            // Сбрасываем стили body
            document.body.classList.remove('modal-open');
            document.body.style.overflow = '';
            document.body.style.paddingRight = '';
        }
    };

    // Переопределяем глобальный объект
    bootstrap.Modal = PatchedModal;

    // Инициализация при загрузке
    document.addEventListener('DOMContentLoaded', function() {
        // Очищаем старые backdrop при загрузке
        const cleanup = function() {
            const backdrops = document.querySelectorAll('.modal-backdrop');
            if (backdrops.length > 0 && modalStack.length === 0) {
                backdrops.forEach(backdrop => {
                    if (backdrop.parentNode) {
                        backdrop.parentNode.removeChild(backdrop);
                    }
                });

                document.body.classList.remove('modal-open');
                document.body.style.overflow = '';
                document.body.style.paddingRight = '';
            }
        };

        // Выполняем сразу и через задержку
        cleanup();
        setTimeout(cleanup, 1000);
    });

    // Экспортируем патч
    window.BootstrapModalPatch = {
        modalStack: modalStack,
        cleanupAllBackdrops: function() {
            document.querySelectorAll('.modal-backdrop').forEach(b => b.remove());
            document.body.classList.remove('modal-open');
            modalStack = [];
        }
    };
})();