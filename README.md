# Motion Extraction

Приложение за извличане на движение от клип или от камера. Кадърът се обръща, прави се полупрозрачен и се забавя. Неподвижното става сиво, движението остава цветно.

Има версия за телефон и версия за Windows.

## Ново във версия 1.26

- Телефон: когато излезе нова версия, долу вляво на празния екран се показва стрелка с номера ѝ. Натисни я, за да отвориш страницата за изтегляне. Проверката става веднъж при отваряне. Без интернет нищо не се показва.
- Windows: **Експорт** вече пренася звука от оригиналния клип. **Запис** е без звук.
- Windows: същият QR код с обяснение като в телефона, долу вдясно на празната картина. Натисни го, за да се уголеми, и пак, за да се запази като снимка в `Pictures\Motion Extraction`.
- Windows: **Експорт** вече работи и с клипове с необичаен брой кадри в секунда (например бавен запис от телефон).

Промените в по-старите версии са в [Releases](https://github.com/smouky577/motion-extraction/releases).

## Телефон

Свали **Motion-Extraction-1.26.apk** от [Releases](https://github.com/smouky577/motion-extraction/releases) и го инсталирай. Ако Android попита, разреши инсталация от този файл.

Кодът за телефона е в папката `android`.

## Windows

Свали **Motion-Extraction-1.26.exe** от [Releases](https://github.com/smouky577/motion-extraction/releases) и го пусни с двоен клик. Не се инсталира нищо друго, Python не е нужен. Файлът може да стои навсякъде, например на работния плот или на флашка.

Първото пускане отнема няколко секунди. Ако Windows покаже „Windows protected your PC“, натисни **More info** и после **Run anyway**. Това се случва, защото файлът не е подписан.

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

## New in version 1.26

- Phone: when a new version is out, an arrow with its number shows in the bottom left corner of the empty screen. Tap it to open the download page. The check runs once when the app opens. Without internet nothing is shown.
- Windows: **Export** now keeps the sound of the original clip. **Record** has no sound.
- Windows: the same help QR code as on the phone, in the bottom right corner of the empty picture. Click it to make it big, and click again to save it as a picture in `Pictures\Motion Extraction`.
- Windows: **Export** now also works with clips that have an unusual frame rate (for example slow motion from a phone).

Changes in older versions are in [Releases](https://github.com/smouky577/motion-extraction/releases).

## Phone

Download **Motion-Extraction-1.26.apk** from [Releases](https://github.com/smouky577/motion-extraction/releases) and install it. Allow installation from this file if Android asks.

The phone source is in the `android` folder.

## Windows

Download **Motion-Extraction-1.26.exe** from [Releases](https://github.com/smouky577/motion-extraction/releases) and double-click it. Nothing else needs to be installed, and Python is not needed. The file can live anywhere, for example on the desktop or a USB stick.

The first start takes a few seconds. If Windows shows "Windows protected your PC", click **More info** and then **Run anyway**. This happens because the file is not signed.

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
