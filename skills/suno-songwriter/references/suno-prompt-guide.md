# Руководство по стилевым промптам Suno

## 1. Из чего собирать промпт

Рекомендуемый порядок:

1. Основной жанр.
2. Дополнительные жанровые влияния.
3. Настроение и энергетика.
4. Тип вокала.
5. Манера исполнения.
6. Инструменты.
7. Ритмическая основа.
8. Музыкальная динамика.
9. Характер продакшена.
10. Ограничения, если они нужны.

Не обязательно использовать все пункты в каждом промпте.

## 2. Примерная формула

`[Genre], [secondary influences], [vocal type and delivery], [mood], [main instruments], [rhythm and tempo], [arrangement], [production].`

Это подсказка для построения промпта, а не обязательный шаблон.

## 3. Вокал

Уточняй не только пол вокалиста, но и характер исполнения:

- warm male lead vocals;
- confident female lead vocals;
- raspy baritone;
- playful theatrical delivery;
- intimate storytelling;
- powerful anthemic chorus;
- clear Russian diction;
- natural Russian word stress.

Избегай противоречий вроде «soft intimate whisper» и «aggressive powerful belting» для одного и того же фрагмента, если это не намеренная динамика.

## 4. Инструменты

Выбирай инструменты, характерные для жанра и конкретной задумки.

Примеры:
- dance-pop: synth plucks, electronic bass, four-on-the-floor drums;
- ska-rock: offbeat electric guitar, brass section, punchy live drums;
- Odessa / klezmer influence: clarinet, accordion, expressive brass;
- acoustic folk-pop: acoustic guitar, light percussion, warm strings.

Не перечисляй все инструменты подряд. Выбери несколько основных, которые формируют узнаваемое звучание.

## 5. Управление длиной

Если Suno создаёт слишком длинные проигрыши, используй конкретные ограничения:

- short intro;
- minimal instrumental transitions;
- immediate vocal entry;
- no extended instrumental breaks;
- no long solos;
- immediate ending.

Если требуется инструментальное соло, укажи его явно и ограничь желаемую продолжительность.

Такие указания повышают определённость задачи, но не гарантируют точного соблюдения длительности.

## 6. Exclude Styles

Используй отдельный список нежелательных характеристик, если они действительно мешают результату.

Например:
`long instrumental breaks, extended solos, ambient interludes, choir`

Не добавляй в исключения то, что одновременно требуется в основном промпте.

## 7. Не перегружай промпт

- Убирай дублирующие прилагательные.
- Не перечисляй синонимы ради объёма.
- Не добавляй инструменты, не связанные с жанром.
- Не описывай каждую секцию одинаковыми длинными инструкциями.
- Стремись к компактному промпту, обычно до 1000 символов, если пользователь не указал другое ограничение.

## 8. Разделяй Style Prompt и Section Tags

Style Prompt описывает общее звучание песни.

Section Tags описывают локальную динамику отдельных частей.

Пример:
- Style: energetic ska-rock, Odessa street chanson influence, female lead vocals, clarinet, accordion, brass.
- Verse tag: playful storytelling vocals, bouncy rhythm.
- Chorus tag: explosive brass, powerful singalong vocals.

Не дублируй весь Style Prompt в каждом теге.
