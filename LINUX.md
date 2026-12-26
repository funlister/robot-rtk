# OmniTune для Linux (Ubuntu / Debian, x86_64)

OmniTune работает с ESP32 по USB и не требует отдельной прошивки для Linux. Перед настройкой зафиксируйте шасси на подставке, вывесьте колёса, отключите силовое питание и подготовьте независимый выключатель двигателей.

## Готовая сборка

После публикации релиза скачайте [OmniTune-linux-x86_64.tar.gz](https://github.com/funlister/robot-rtk/releases/latest/download/OmniTune-linux-x86_64.tar.gz). Архив предназначен для 64-разрядного Linux; предполагаемая сборочная среда — Ubuntu 22.04. Нужна графическая сессия X11 или XWayland. Python и pyserial отдельно для сборки не требуются.

```bash
tar -xzf OmniTune-linux-x86_64.tar.gz
chmod +x OmniTune
./OmniTune
```

На минимальной системе для запуска GUI могут потребоваться `libx11-6`, `libxext6`, `libxft2`, `libxrender1`, `libfontconfig1` и `fonts-dejavu-core`. Не запускайте GUI через sudo. При наличии SHA256SUMS.txt из релиза проверьте сумму архива (`sha256sum OmniTune-linux-x86_64.tar.gz`).

## Запуск из исходников

В терминале из каталога проекта установите зависимости и создайте отдельное окружение:

```bash
sudo apt update
sudo apt install python3 python3-venv python3-tk fonts-dejavu-core
python3 -m venv .venv
.venv/bin/python -m pip install pyserial==3.5
bash ./run-omnitune.sh
```

Можно запустить напрямую: `.venv/bin/python OmniTune.py`. Для проверки интерфейса без платы используйте `bash ./run-omnitune.sh --check`.

## Доступ к USB-порту

Подключите ESP32 USB-кабелем передачи данных, не включая двигатели. В Linux типичные порты — `/dev/ttyUSB0` и `/dev/ttyACM0`, номер может отличаться. Посмотреть порты можно командой `ls -l /dev/ttyUSB* /dev/ttyACM*` (отсутствие одного типа допустимо). Из исходников доступен также `.venv/bin/python -m serial.tools.list_ports`.

В Ubuntu/Debian доступ к таким устройствам обычно даёт группа `dialout`. Если прав нет, проверьте группу порта через `ls -l`, затем выполните:

```bash
sudo usermod -aG dialout "$USER"
```

Выйдите из графической сессии и войдите снова (или перезагрузитесь). Проверьте `id -nG`. Не меняйте права устройства на общедоступные и не запускайте OmniTune от root. Закройте другие программы, занявшие порт. При подключении нового устройства откройте список USB снова. Проверка адаптера CP210x (VID 10C4, PID EA60, серийный номер 0001) сохранена: произвольный порт не допускается к управлению.

## Проверки без оборудования (исходники)

```bash
.venv/bin/python test_robot.py
.venv/bin/python test_tuning.py
.venv/bin/python test_omnitune_ui.py
```

Для работы на стенде следуйте [Инструкция.txt](Инструкция.txt) и [README.md](README.md). При сбое выключите силовое питание; программный STOP не заменяет независимый выключатель.
