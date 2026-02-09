class Slider {
    constructor(container, images) {
        this.container = container;
        this.images = images;
        this.slider = container.querySelector('.slider');
        this.prevBtn = container.querySelector('.left');
        this.nextBtn = container.querySelector('.right');
        this.indicatorsContainer = container.querySelector('.slider-indicators');

        // Начинаем с середины (набор оригинальных слайдов)
        this.currentIndex = this.images.length;
        this.isAnimating = false;

        this.init();
        this.setupEventListeners();
        this.updateSlider();
    }

    init() {
        // Создаем клоны для бесконечной прокрутки
        const slides = [...this.images, ...this.images, ...this.images];

        slides.forEach((image, index) => {
            const slide = document.createElement('div');
            slide.className = 'slide';
            slide.innerHTML = `
          <div class="slide-inner">
            <img src="${image}" alt="Slide ${index + 1}">
          </div>
        `;
            this.slider.appendChild(slide);
        });

        // Создаем индикаторы
        this.images.forEach((_, index) => {
            const indicator = document.createElement('div');
            indicator.className = 'indicator';
            if (index === 0) indicator.classList.add('active');
            indicator.addEventListener('click', () => this.goToSlide(index));
            this.indicatorsContainer.appendChild(indicator);
        });
    }

    setupEventListeners() {
        this.prevBtn.addEventListener('click', () => this.prev());
        this.nextBtn.addEventListener('click', () => this.next());

        // Обработка окончания анимации
        this.slider.addEventListener('transitionend', () => {
            this.isAnimating = false;
            this.correctPosition();
        });

        // Адаптация к изменению размера окна
        window.addEventListener('resize', () => {
            this.updateSlider();
        });
    }

    correctPosition() {
        const middleStart = this.images.length;
        const middleEnd = this.images.length * 2 - 1;

        if (this.currentIndex > middleEnd) {
            // Перешли за правую границу - возвращаем в начало середины
            this.currentIndex = middleStart;
            this.slider.style.transition = 'none';
            this.updateSlider();
            // Принудительный reflow
            this.slider.offsetHeight;
            this.slider.style.transition = 'transform 0.5s ease-in-out';
        } else if (this.currentIndex < middleStart) {
            // Перешли за левую границу - возвращаем в конец середины
            this.currentIndex = middleEnd;
            this.slider.style.transition = 'none';
            this.updateSlider();
            // Принудительный reflow
            this.slider.offsetHeight;
            this.slider.style.transition = 'transform 0.5s ease-in-out';
        }
    }

    updateSlider() {
        const slideWidth = 100 / this.getVisibleSlides();
        this.slider.style.transform = `translateX(-${this.currentIndex * slideWidth}%)`;
        this.updateIndicators();
    }

    getVisibleSlides() {
        const width = window.innerWidth;
        if (width <= 520) return 1;
        if (width <= 1040) return 2;
        return 3;
    }

    updateIndicators() {
        const indicators = this.indicatorsContainer.querySelectorAll('.indicator');
        // Вычисляем реальный индекс с учетом того, что мы в середине
        const realIndex = (this.currentIndex - this.images.length) % this.images.length;
        const normalizedIndex = realIndex >= 0 ? realIndex : realIndex + this.images.length;

        indicators.forEach((indicator, index) => {
            indicator.classList.toggle('active', index === normalizedIndex);
        });
    }

    prev() {
        if (this.isAnimating) return;
        this.isAnimating = true;
        this.currentIndex--;
        this.updateSlider();
    }

    next() {
        if (this.isAnimating) return;
        this.isAnimating = true;
        this.currentIndex++;
        this.updateSlider();
    }

    goToSlide(index) {
        if (this.isAnimating) return;
        this.isAnimating = true;
        // Переходим к слайду в середине (оригинальные слайды)
        this.currentIndex = this.images.length + index;
        this.updateSlider();
    }
}

// Замените эти пути на ваши реальные изображения
const images = [
    'image1.jpg',
    'image2.jpg',
    'image3.jpg',
    'image4.jpg',
    'image5.png',
    'image6.jpeg'
];

// Инициализация слайдера
document.addEventListener('DOMContentLoaded', () => {
    const container = document.querySelector('.slider-container');
    new Slider(container, images);
});