# بوت التوظيف (إعداد مرة وحدة)
1. ارفع هذي الملفات على GitHub (مستودع خاص) واربطه بمشروع Railway جديد.
2. Variables:
   - BOT_TOKEN : توكن البوت الرئيسي
   - OWNER_ID : الآيدي مالتك
   - RAILWAY_API_TOKEN : من railway.com/account/tokens
   - RAILWAY_WORKSPACE_ID : آيدي الـworkspace (إذا طلع خطأ workspace)
   - MAX_BOTS : حد البوتات لكل عضو (افتراضي 1)
3. أضف Volume للخدمة على المسار /data حتى ما تضيع القوالب.

## شرط ملف البوت (ZIP)
- فيه Dockerfile أو requirements.txt أو package.json، ويحدد أمر التشغيل.
- يقرأ التوكن من BOT_TOKEN (أو TOKEN) والمالك من OWNER_ID، مو مكتوب داخل الكود.
