# Помощь · Troubleshooting

[Русский README](README.md) · [English README](README.en.md)

## Русский

| Симптом | Что проверить |
|---|---|
| Каталог не открывается | Выберите корень Dota 2, содержащий `game\dota\pak01_dir.vpk`. Дождитесь окончания обновления Steam. При повреждении архивов проверьте целостность файлов в Steam. |
| Предметы устарели, названия не сменились | Выберите нужный язык предметов. Нажмите **Настройки → Обслуживание → Пересобрать список** и перезапустите Chameleon. При необходимости сначала сохраните пресет. |
| Иконка есть, названия или редкости нет | Закройте игру. Откройте 16.2.3, загрузите пресет и нажмите **Применить**. Проверьте **Настройки → Последний результат**. Игра показывает название по своему словарю. При отсутствии перевода укажите язык игры и ID предмета в сообщении об ошибке. |
| Применено частично или сборка остановлена | Проверьте модель стиля и доступность файла фона. При обновлении игры перезапустите Chameleon. При полном отказе прежний VPK сохраняется. Для удаления мода используйте **Сброс**. |
| Появилось предупреждение о курсорах | Сохраните копию профиля. Старый журнал без пути к игре восстанавливайте прежней версией только в исходной установке. Если файлы менялись вручную или через Steam, сначала сравните обе копии. При конфликте 16.2.3 сохраняет данные и журнал для повторной попытки. |
| Нет картинки или реплики | Проверьте источник изображений и очистите кеш иконок. Не у каждого предмета есть изображение. Для звука проверьте микшер Windows. Следующая реплика доступна у поддерживаемых голосовых наборов. |
| Модель сменилась, а иконка слота осталась старой | Заново примените набор и откройте **Настройки → Последний результат**. Если в игре нет отдельной картинки для стиля, Chameleon использует иконку предмета. Если у самого предмета нет доступной иконки, в отчёте будет указано, что сохранена стандартная картинка слота. |
| Диктор виден, но в матче тишина | Закройте Dota 2. Откройте новую сборку Chameleon, выберите диктора и мегакиллы и снова нажмите **Применить**. Проверьте оба набора в **Настройки → Последний результат**. В Dota 2 используйте стандартные предметы в обоих слотах. Они получат названия и иконки выбранных наборов. В настройках звука проверьте уровни **Игра** и **Речь существ**. Если включён сброс при выходе, оставьте Chameleon открытым на время игры. |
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
| Correct icon, missing name or rarity | Close Dota 2. Load the preset in 16.2.3, click **Apply** and check **Settings → Last result**. The game resolves the name from its own language files. Include the game language and item ID when reporting a missing translation. |
| Partial or failed build | Check the selected style's model and the background file. Restart Chameleon if the game updated. If no changes could be applied, the previous VPK stays in place. Use **Restore** to remove the mod. |
| Cursor backup warning | Back up the profile. For an old manifest without a game path, use the previous version to restore cursors only in the original installation. If Steam or a manual edit changed a file, compare both copies first. On conflict, 16.2.3 preserves the files and manifest for a retry. |
| Missing artwork or audio | Check the image source and clear the icon cache. Some entries lack artwork. Check the Windows volume mixer. Next line is available for supported voice packs. |
| The model changed but the slot icon stayed the same | Apply your loadout again and open **Settings → Last result**. A style with no artwork uses the item's icon. If the item itself has no usable icon, the report indicates when Chameleon kept the original slot image. |
| Voice pack visible but silent in a match | Close Dota 2. Open the updated Chameleon build, select the announcer and mega-kills and click **Apply** again. Check both packs in **Settings → Last result**. In Dota 2, use the default items in both slots. They show the names and icons of your picks. Check the **Game Sounds** and **Unit Speech** levels in audio settings. Keep Chameleon open while playing if Restore on exit is enabled. |
| Mod disappeared | Restore on exit is enabled by default. Load a preset and click **Apply**. Check the mod switch, update status and **Last result**. |
| Apply or Restore fails | Close Dota 2, let the build finish and check disk space and write permissions. If another manager owns the search paths, restore its changes using that manager. Retry Restore. Keep backups. |
| Client integrity warning | Click **Restore**, then open Dota 2 properties in Steam and verify integrity under **Installed Files**. |
| Window flickers | Enable **Software rendering** and restart. For menu background problems, try PNG or JPEG. Converting video needs external FFmpeg. |

For a [bug report](https://github.com/therample/dota2-chameleon/issues), include the version, item, category and steps. Redact personal paths and launch parameters from any excerpt of `%USERPROFILE%\.chameleon\chameleon.log`.
