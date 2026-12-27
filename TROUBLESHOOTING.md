# Помощь · Troubleshooting

[Русский README](README.md) · [English README](README.en.md)

## Русский

| Симптом | Что проверить |
|---|---|
| Каталог не открывается | Выберите корень Dota 2, содержащий `game\dota\pak01_dir.vpk`. Дождитесь окончания обновления Steam. При повреждении архивов проверьте целостность файлов в Steam. |
| Предметы устарели, названия не сменились | Выберите нужный язык предметов. Нажмите **Настройки → Обслуживание → Пересобрать список** и перезапустите Chameleon. При необходимости сначала сохраните пресет. |
| Нет картинки или реплики | Проверьте источник изображений и очистите кеш иконок. Не у каждого предмета есть изображение. Для звука проверьте микшер Windows. Следующая реплика доступна у поддерживаемых голосовых наборов. |
| Мод исчез | При выходе по умолчанию выполняется сброс. Загрузите пресет и нажмите **Применить**. Проверьте переключатель мода, состояние после обновления и **Последний результат**. |
| Сбой установки или сброса | Закройте Dota 2, дождитесь окончания сборки, проверьте место на диске и права на запись. Если другой менеджер изменил пути поиска, восстановите его изменения средствами этого менеджера. Повторите сброс. Сохраните резервные копии. |
| Клиент сообщает о нарушении целостности | Уберите мод через **Сброс**, затем в Steam откройте свойства Dota 2 → **Установленные файлы** и запустите проверку целостности. |
| Окно мерцает | Включите **Программную отрисовку** и перезапустите приложение. Для проверки фона попробуйте PNG или JPEG. Для преобразования видео нужен внешний FFmpeg. |

Если проблема осталась, укажите версию, имя предмета, категорию и действия до сбоя. Журнал находится в `%USERPROFILE%\.chameleon\chameleon.log`. Перед публикацией удалите персональные пути и параметры запуска.

## English

| Symptom | What to check |
|---|---|
| Catalog fails to load | Select the Dota 2 root containing `game\dota\pak01_dir.vpk`. Let Steam finish updating and verify game files if an archive is damaged. |
| Outdated items or names | Select the item language. Choose **Settings → Maintenance → Rebuild list** and restart. Save a preset first if needed. |
| Missing artwork or audio | Check the image source and clear the icon cache. Some entries lack artwork. Check the Windows volume mixer. Next line is available for supported voice packs. |
| Mod disappeared | Restore on exit is enabled by default. Load a preset and click **Apply**. Check the mod switch, update status and **Last result**. |
| Apply or Restore fails | Close Dota 2, let the build finish and check disk space and write permissions. If another manager owns the search paths, restore its changes using that manager. Retry Restore. Keep backups. |
| Client integrity warning | Click **Restore**, then open Dota 2 properties in Steam and verify integrity under **Installed Files**. |
| Window flickers | Enable **Software rendering** and restart. For menu background problems, try PNG or JPEG. Converting video needs external FFmpeg. |

For a [bug report](https://github.com/therample/dota2-chameleon/issues), include the version, item, category and steps. Redact personal paths and launch parameters from any excerpt of `%USERPROFILE%\.chameleon\chameleon.log`.
