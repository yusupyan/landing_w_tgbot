const services = [
    {
        img: "/tattoo-machine_1.png",
        alt: "Мини-тату",
        title: "Мини-тату",
        text: "Небольшая татуировка, идеально подходит для первой работы.",
        price: "от 2500 ₽"
    },
    {
        img: "/tattoo-machine_2.png",
        alt: "Средняя татуировка",
        title: "Средняя татуировка",
        text: "Детализированные рисунки, которые займут от 1 до 3 часов.",
        price: "от 6000 ₽"
    },
    {
        img: "/tattoo_1.png",
        alt: "Большая татуировка",
        title: "Большая татуировка",
        text: "Работа на крупной зоне (спина, рука, бедро). Индивидуальный дизайн.",
        price: "от 12000 ₽"
    },
    {
        img: "/tattoo_2.png",
        alt: "Исправление старой тату",
        title: "Исправление старой тату",
        text: "Обновление или перекрытие старых татуировок в новом стиле.",
        price: "от 4000 ₽"
    }
];

document.getElementById('grid').innerHTML =
    services.map(s => `
    <div class="service-card">
        <img src="${s.img}" alt="${s.alt}">
        <h4>${s.title}</h4>
        <p>${s.text}</p>
        <span class="price">${s.price}</span>
    </div>
  `).join('');
