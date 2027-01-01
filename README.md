# بوت التوظيف (إعداد مرة وحدة)
1. ارفع هذي الملفات على GitHub (مستودع خاص) واربطه بمشروع Railway جديد.
2. Variables:
   - BOT_TOKEN : توكن البوت الرئيسي
   - OWNER_ID : الآيدي مالتك
   - RAILWAY_API_TOKEN : من railway.com/account/tokens
   - RAILWAY_WORKSPACE_ID : آيدي الـworkspace (إذا طلع خطأ workspace)
   - MAX_BOTS : حد البوتات العاملة لكل عضو (افتراضي 5)
   - OWNER_LINK : رابطك، مثل https://t.me/username (لزر التواصل)
3. أضف Volume للخدمة على المسار /data حتى ما تضيع القوالب.

## شرط ملف البوت (ZIP)
- يحفظ ملف ذاكرته وبياناته في المجلد DATA_DIR (‏/data) حتى ما تضيع.
- فيه Dockerfile أو requirements.txt أو package.json، ويحدد أمر التشغيل.
- يقرأ التوكن من BOT_TOKEN (أو TOKEN) والمالك من OWNER_ID، مو مكتوب داخل الكود.
