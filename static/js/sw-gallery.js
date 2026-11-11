document.addEventListener('DOMContentLoaded', function() {
    // Конфигурация
    const config = {
        itemsPerPage: 20,
        currentPage: 1,
        totalItems: 80,
        loadedImages: new Set()
    };

    const categoryButtons = document.querySelectorAll('#categoryFilter button');
    const galleryContainer = document.getElementById('galleryContainer');
    const noPhotosMessage = document.getElementById('noPhotosMessage');

    // Функция для загрузки изображений с пагинацией
    function loadGalleryItems(category = 'all', page = 1) {
        galleryContainer.innerHTML = '';
        noPhotosMessage.style.display = 'none';

        // Показываем скелетоны для loading state
        showSkeletonLoaders();

        // Получаем элементы для текущей страницы
        const items = getItemsForCategoryAndPage(category, page);

        // Имитируем задержку для демонстрации
        setTimeout(() => {
            renderGalleryItems(items);
        }, 300);
    }

    function showSkeletonLoaders() {
        const skeletonCount = config.itemsPerPage;
        let skeletonHTML = '';

        for (let i = 0; i < skeletonCount; i++) {
            skeletonHTML += `
                <div class="col-12 col-sm-6 col-md-4 col-lg-3 mb-4">
                    <div class="gallery-card skeleton">
                        <div class="gallery-image lazy"></div>
                    </div>
                </div>
            `;
        }

        galleryContainer.innerHTML = skeletonHTML;
    }

    function getItemsForCategoryAndPage(category, page) {
        const allItems = document.querySelectorAll('.gallery-item');
        const filteredItems = category === 'all'
            ? allItems
            : Array.from(allItems).filter(item =>
                item.getAttribute('data-category') === category);

        const start = (page - 1) * config.itemsPerPage;
        const end = start + config.itemsPerPage;

        return filteredItems.slice(start, end);
    }

    function renderGalleryItems(items) {
        if (items.length === 0) {
            noPhotosMessage.style.display = 'block';
            galleryContainer.innerHTML = '';
            return;
        }

        let galleryHTML = '';

        items.forEach(item => {
            const clone = item.cloneNode(true);
            galleryHTML += clone.outerHTML;
        });

        galleryContainer.innerHTML = galleryHTML;

        // Инициализируем lazy loading для загруженных изображений
        initLazyLoading();

        // Инициализируем клики по карточкам
        initGalleryCards();
    }

    // Улучшенный lazy loading
    function initLazyLoading() {
        const lazyImages = document.querySelectorAll('img.lazy');

        if ('IntersectionObserver' in window) {
            const imageObserver = new IntersectionObserver((entries, observer) => {
                entries.forEach(entry => {
                    if (entry.isIntersecting) {
                        const img = entry.target;
                        loadImage(img);
                        observer.unobserve(img);
                    }
                });
            }, {
                rootMargin: '50px 0px',
                threshold: 0.1
            });

            lazyImages.forEach(img => imageObserver.observe(img));
        } else {
            // Fallback для старых браузеров
            lazyImages.forEach(img => {
                if (isInViewport(img)) {
                    loadImage(img);
                }
            });

            window.addEventListener('scroll', throttle(() => {
                lazyImages.forEach(img => {
                    if (!img.classList.contains('loaded') && isInViewport(img)) {
                        loadImage(img);
                    }
                });
            }, 200));
        }
    }

    function loadImage(img) {
        const src = img.getAttribute('data-src');
        if (!src || config.loadedImages.has(src)) return;

        config.loadedImages.add(src);

        const image = new Image();
        image.src = src;
        image.onload = () => {
            img.src = src;
            img.classList.remove('lazy');
            img.classList.add('loaded');
        };
        image.onerror = () => {
            console.error('Failed to load image:', src);
            img.classList.add('error');
        };
    }

    function isInViewport(element) {
        const rect = element.getBoundingClientRect();
        return (
            rect.top >= 0 &&
            rect.left >= 0 &&
            rect.bottom <= (window.innerHeight || document.documentElement.clientHeight) &&
            rect.right <= (window.innerWidth || document.documentElement.clientWidth)
        );
    }

    function throttle(func, limit) {
        let inThrottle;
        return function() {
            const args = arguments;
            const context = this;
            if (!inThrottle) {
                func.apply(context, args);
                inThrottle = true;
                setTimeout(() => inThrottle = false, limit);
            }
        };
    }

    function initGalleryCards() {
        const galleryCards = document.querySelectorAll('.gallery-card');
        galleryCards.forEach(card => {
            card.addEventListener('click', function() {
                const fullSrc = this.getAttribute('data-full-src');
                if (fullSrc) {
                    const modalPhoto = document.getElementById('modalPhoto');
                    const downloadLink = document.getElementById('downloadLink');

                    // Предзагрузка изображения для модального окна
                    const img = new Image();
                    img.src = fullSrc;
                    img.onload = () => {
                        modalPhoto.src = fullSrc;
                        downloadLink.href = fullSrc;
                        downloadLink.download = 'photo_' + Date.now() + '.jpg';

                        // Показываем модальное окно
                        const modal = new bootstrap.Modal(document.getElementById('photoModal'));
                        modal.show();
                    };
                }
            });
        });
    }

    // Обработчики фильтров
    categoryButtons.forEach(button => {
        button.addEventListener('click', function() {
            categoryButtons.forEach(btn => btn.classList.remove('active'));
            this.classList.add('active');

            const selectedCategory = this.getAttribute('data-category');
            config.currentPage = 1;
            loadGalleryItems(selectedCategory, config.currentPage);
        });
    });

    // Инициализация пагинации
    function initPagination() {
        const paginationLinks = document.querySelectorAll('.page-link');
        paginationLinks.forEach(link => {
            link.addEventListener('click', function(e) {
                e.preventDefault();
                const page = parseInt(this.getAttribute('data-page'));
                if (page && page !== config.currentPage) {
                    config.currentPage = page;
                    const activeCategory = document.querySelector('#categoryFilter .active').getAttribute('data-category');
                    loadGalleryItems(activeCategory, page);

                    // Скроллим к началу галереи
                    galleryContainer.scrollIntoView({ behavior: 'smooth' });
                }
            });
        });
    }

    // Preconnect для CDN
    const preconnectLinks = [
        'https://storage-623.s3hoster.by'
    ];

    preconnectLinks.forEach(link => {
        const preconnect = document.createElement('link');
        preconnect.rel = 'preconnect';
        preconnect.href = link;
        preconnect.crossOrigin = 'anonymous';
        document.head.appendChild(preconnect);

        const dnsPrefetch = document.createElement('link');
        dnsPrefetch.rel = 'dns-prefetch';
        dnsPrefetch.href = link;
        document.head.appendChild(dnsPrefetch);
    });

    // Preload первые несколько изображений
    function preloadCriticalImages() {
        const criticalImages = [
            'https://storage-623.s3hoster.by/gallery/all/1.jpg',
            'https://storage-623.s3hoster.by/gallery/all/2.jpg',
            'https://storage-623.s3hoster.by/gallery/all/3.jpg'
        ];

        criticalImages.forEach(src => {
            const link = document.createElement('link');
            link.rel = 'preload';
            link.as = 'image';
            link.href = src;
            document.head.appendChild(link);
        });
    }

    // Инициализация
    preloadCriticalImages();
    loadGalleryItems('all', 1);
    initPagination();

    // Service Worker для кэширования
    if ('serviceWorker' in navigator) {
        navigator.serviceWorker.register('/sw-gallery.js')
            .then(reg => console.log('Gallery SW registered:', reg))
            .catch(err => console.error('Gallery SW registration failed:', err));
    }
});