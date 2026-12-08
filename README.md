# НИИ-7 · Колонии

Автономная симуляция жизни для экрана на электронных чернилах. На поле 192×108 клеток растут колонии, травоядные переносят споры, а хищники преследуют добычу. Одна партия длится 14 суток. Затем колонии начинают осваивать новую карту, а особи, их родословные и мутации переходят в следующую партию. [Как читать карту и счётчики](docs/COLONIES.txt)

![Изменение колоний в течение партии](docs/colonies.gif)

## Первый кадр на компьютере

В терминале macOS или Linux выполните команды из корня проекта. Для кадра и тестов достаточно Python 3, NumPy и Pillow.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m nii7.main --colonies --png preview.png --seed 7 --steps 900
```

Откройте `preview.png`. Параметр `--seed` задаёт начальный мир, а `--steps` определяет, через сколько тактов его нарисовать.

Для быстрой проверки симуляции выполните `python -m unittest tests.test_colonies`. Полный набор запускается командой `python -m unittest discover -s tests` и включает прогон на 100 000 тактов.

## Установка на Raspberry Pi

Конфигурация рассчитана на Raspberry Pi 3 с пользователем `pi` и монохромной панелью 7,5″ 800×480 с Waveshare HAT и драйвером `epd7in5_V2`. Команды для чистой установки выполняются в Raspberry Pi OS из корня скачанного проекта, например `/home/pi/nii7-petri`.

```sh
sudo apt update
sudo apt install python3-venv python3-numpy python3-pil python3-spidev python3-rpi.gpio
sudo raspi-config nonint do_spi 0
sudo install -d -o pi -g pi /home/pi/nii7 /home/pi/nii7-colonies-v3
sudo -u pi cp -R nii7 vendor /home/pi/nii7-colonies-v3/
sudo -u pi python3 -m venv --system-site-packages /home/pi/nii7/.venv
sudo install -m 644 deploy/nii7-colonies.service /etc/systemd/system/nii7.service
sudo systemctl daemon-reload
sudo systemctl enable --now nii7.service
journalctl -u nii7.service -n 30 --no-pager
```

Строка `DISPLAY_OK` в журнале подтверждает, что драйвер завершил вывод кадра. Если SPI только что включён и устройство `/dev/spidev0.0` ещё не появилось, перезагрузите Pi. Служба стартует автоматически. Она обновляет кадр каждые три минуты и сохраняет партию в `/home/pi/nii7-colonies-v3/world.json`.

## Погода, Jev и драйвер

Служба использует прогноз погоды для Москвы. Если прогноз недоступен, симуляция продолжает работать. Поставщик данных — Норвежский метеорологический институт (MET Norway). [Locationforecast](https://api.met.no/weatherapi/locationforecast/2.0/documentation) · [Лицензия данных CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)

Jev по желанию предлагает игровые события через платный API RouterAI. По умолчанию он выключен, и игра запускается без ключа. Для подключения скопируйте `deploy/jev.env.example` в `/home/pi/.config/nii7/jev.env`, установите `NII7_JEV_ENABLED=1` и сохраните отдельный ключ в `routerai.key` в той же папке. Владельцем ключа должен быть `pi`, права доступа — `600`. После настройки выполните `sudo systemctl restart nii7.service`. [Пример настроек Jev](deploy/jev.env.example)

Драйвер e-paper предоставила команда Waveshare. Авторство и условия распространения сохранены в заголовках исходных файлов. [Драйвер панели](vendor/waveshare_epd/epd7in5_V2.py) · [Интерфейс GPIO и SPI](vendor/waveshare_epd/epdconfig.py)
