// Оптимизация загрузки шрифтов
document.addEventListener('DOMContentLoaded', function() {
    // Проверяем, загрузился ли шрифт
    function checkFontLoaded(fontName) {
        return document.fonts.check(`1em "${fontName}"`);
    }

    // Если шрифт не загрузился через 1 секунду, показываем контент
    setTimeout(function() {
        if (!checkFontLoaded('Bebas Neue')) {
            document.documentElement.classList.add('fonts-loaded-fallback');
            console.warn('Шрифт Bebas Neue не загрузился, используем fallback');
        } else {
            document.documentElement.classList.add('fonts-loaded');
        }
    }, 5000);

    // Предзагрузка критичных шрифтов
    const criticalFonts = [
        new FontFace('Bebas Neue', 'url(/static/fonts/BebasNeue-Regular.woff2) format("woff2")'),
    ];

    Promise.all(criticalFonts.map(font => font.load()))
        .then(loadedFonts => {
            loadedFonts.forEach(font => document.fonts.add(font));
            document.documentElement.classList.add('fonts-loaded');
        })
        .catch(error => {
            console.error('Ошибка загрузки шрифтов:', error);
            document.documentElement.classList.add('fonts-loaded-fallback');
        });
});