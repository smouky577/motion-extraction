# Motion Extraction

Приложение за извличане на движение от клип или от камера. Кадърът се обръща, прави се полупрозрачен и се забавя. Неподвижното става сиво, движението остава цветно.

Има версия за телефон и версия за Windows.

## Телефон

Свали **Motion-Extraction-1.4.apk** от [Releases](https://github.com/smouky577/motion-extraction/releases) и го инсталирай. Ако Android попита, разреши инсталация от този файл.

Кодът за телефона е в папката `android`.

Горе са **Отвори**, **Камера** и **Запис**, долу **Пусни**, **Експорт** и **Демо**. Жълтото показва какво е пуснато. Докато гледаш отворен клип, се чува и звукът му. **Експорт** обработва целия клип и пази звука му. **Запис** с камерата записва и звук от микрофона (при първия запис телефонът пита за разрешение). Демото е без звук.

За цял екран цъкни знака долу вдясно на картината. Часът и бутоните на телефона остават, а най-долу е бутонът **Запис**. С „Назад“ или със същия знак се връщаш.

Долу вдясно на черния екран има малък QR код с обяснение на бутоните и плъзгачите. Цъкни го и той става голям. Цъкни още веднъж и се записва като снимка в `Pictures/Motion Extraction`, за да го прочетеш с друг телефон. Ако в GitHub има по-нова версия, долу вляво се показва стрелка нагоре с номера ѝ. Цъкни я и се отваря страницата за сваляне.

## Windows

Свали **Motion-Extraction-1.4.exe** от [Releases](https://github.com/smouky577/motion-extraction/releases) и го пусни с двоен клик. Не се инсталира нищо друго, Python не е нужен. Файлът може да стои навсякъде, например на работния плот или на флашка.

Първото пускане отнема няколко секунди. Ако Windows покаже „Windows protected your PC“, натисни **More info** и после **Run anyway**. Това се случва, защото файлът не е подписан.

Докато гледаш отворен клип, се чува и звукът му. **Експорт** обработва целия клип и пази звука му. **Запис** записва камерата или демото, без звук. Долу вдясно на празната картина има същият QR код с обяснение като в телефона. Цъкни го и той става голям, цъкни още веднъж и се записва като снимка в `Pictures\Motion Extraction`.

### За програмисти

Кодът е в `app.py` (прозорецът) и `engine.py` (ефектът). С Python, OpenCV, NumPy, Pillow, segno и PyAV се пуска с:

```bat
python app.py
```

Иконата се рисува от `make_icon.py` (същата е в телефона). Exe файлът се прави с PyInstaller:

```bat
python build_exe.py
```

Готовият файл е в папка `dist`.

### Ефекти

Вдясно има два режима: **Изместване** и **Ефекти**. Ефектите са същите като в телефона: пресети Капки, Трева, Пара и Луна, седем вида картина и плъзгачи. **Нулирай** връща началните стойности.

---

# Motion Extraction (English)

Motion extraction for a clip or a live camera. The frame is inverted, made half transparent, and delayed. Still areas turn gray. Motion stays in color.

There is a phone app and a Windows app.

## Phone

Download **Motion-Extraction-1.4.apk** from [Releases](https://github.com/smouky577/motion-extraction/releases) and install it. Allow installation from this file if Android asks.

The phone source is in the `android` folder.

At the top are **Open**, **Camera** and **Record**, at the bottom **Play**, **Export** and **Demo**. Yellow shows what is running. An opened clip plays with its sound. **Export** processes the whole clip and keeps its sound. **Record** with the camera also records sound from the microphone (the phone asks for permission the first time). The demo has no sound.

For full screen, tap the sign in the bottom right corner of the picture. The phone's clock and buttons stay, and the **Record** button sits at the bottom. Back or the same sign brings you back.

In the bottom right corner of the black screen there is a small QR code with a guide to the buttons and sliders. Tap it and it gets big. Tap again and it is saved as a picture in `Pictures/Motion Extraction`, so you can read it with another phone. If GitHub has a newer version, an up arrow with its number shows in the bottom left corner. Tap it to open the download page.

## Windows

Download **Motion-Extraction-1.4.exe** from [Releases](https://github.com/smouky577/motion-extraction/releases) and double-click it. Nothing else needs to be installed, and Python is not needed. The file can live anywhere, for example on the desktop or a USB stick.

The first start takes a few seconds. If Windows shows "Windows protected your PC", click **More info** and then **Run anyway**. This happens because the file is not signed.

An opened clip plays with its sound. **Export** processes the whole clip and keeps its sound. **Record** records the camera or the demo, without sound. In the bottom right corner of the empty picture there is the same help QR code as on the phone. Click it and it gets big, click again and it is saved as a picture in `Pictures\Motion Extraction`.

### For developers

The code is in `app.py` (the window) and `engine.py` (the effect). With Python, OpenCV, NumPy, Pillow, segno, and PyAV, run:

```bat
python app.py
```

The icon is drawn by `make_icon.py` (the phone uses the same one). The exe is made with PyInstaller:

```bat
python build_exe.py
```

The finished file is in the `dist` folder.

### Effects

On the right there are two modes: **Delay** and **Effects**. The effects are the same as on the phone: Drops, Grass, Vapor and Moon presets, seven picture modes, and sliders. **Reset** brings back the starting values.
