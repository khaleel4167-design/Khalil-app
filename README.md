# إيمان

تطبيق شخصي للأندرويد والويندوز:
- **التحميل:** فيديو أو صوت من يوتيوب وتيك توك بجودات مختلفة لين 4K (محرك yt-dlp).
- **التاريخ على الشاشة:** بطاقة فيها التاريخ الهجري (أم القرى) والميلادي بالعربي فوق خلفيتك، وتتحدّث كل يوم.
  وفيه زر يشيل البطاقة ويرجّع الخلفية الأصلية.

## التنزيل
- أندرويد: https://github.com/khaleel4167-design/Khalil-app/releases/latest/download/Eman.apk
- ويندوز: https://github.com/khaleel4167-design/Khalil-app/releases/latest/download/Eman-Setup.exe

كل تعديل يُرفع على main، GitHub يبني النسختين تلقائياً وينشرهم في Releases.

## الويندوز
الكود في مجلد `windows/` (بايثون + pywebview). البناء على GitHub يضيف yt-dlp و deno و ffmpeg،
ويفحص التطبيق (`Eman.exe --selftest`) قبل ما يطلع المثبّت.
