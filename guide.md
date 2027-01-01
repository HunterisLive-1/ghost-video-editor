# Ghost Editor — उपयोग गाइड / User Guide

यह दस्तावेज़ बताता है **Ghost Editor क्या है**, **आप इससे क्या कर सकते हैं**, और **इसे चलाने / बिल्ड करने से पहले क्या करें** (venv + packages)।

---

## Ghost Editor क्या है?

**Ghost Editor** एक **डेस्कटॉप वीडियो एडिटर** है (Windows के लिए तैयार) जिसमें:

- **टाइमलाइन** — कई ट्रैक (वीडियो, ओवरले, टेक्स्ट/टाइटल, ऑडियो)
- **प्रीव्यू** — VLC के ज़रिए क्लिप देखना और प्लेबैक
- **एक्सपोर्ट** — FFmpeg से ट्रिम, री-एन्कोड, बैच, या मर्ज्ड टाइमलाइन
- **AI फीचर्स** — Gemini से सबटाइटल, Smart Cut v2, B-roll सुझाव, Maya चैट (जब API key हो)

सारा **लॉजिकल एडिटिंग** ऐप के अंदर होती है; FFmpeg तभी चलता है जब आप **एक्सपोर्ट** या कोई एन्कोड वाला टास्क चलाते हैं।

---

## आप क्या कर सकते हैं? (मुख्य क्षमताएँ)

| क्षेत्र | उदाहरण |
|--------|--------|
| **मीडिया** | लाइब्रेरी से इम्पोर्ट, ड्रैग-ड्रॉप, **Stock** टैब (Pexels/Pixabay — API keys से) |
| **टाइमलाइन** | क्लिप मूव, ट्रिम (बाएँ/दाएँ), स्प्लिट, डिलीट, स्नैप, प्लेहेड |
| **लुक** | ट्रांज़िशन, स्पीड, रीफ्रेम, इफ़ेक्ट्स, कलर + LUT, क्रोमा की, PiP, स्टिकर |
| **टेक्स्ट** | टाइटल / लोअर थर्ड, टेक्स्ट ट्रैक पर ब्लॉक |
| **ऑडियो** | मिक्सर — वॉल्यूम, पैन, म्यूट, सोलो |
| **एक्सपोर्ट** | सेटिंग्स डायलॉग, सिंगल क्लिप, बैच, सिंगल मर्ज्ड फ़ाइल |
| **AI** | सबटाइटल + SRT / बर्न-इन, Smart Cut, B-roll आइडियाज़, Maya डॉक |
| **कंफ़र्ट** | **Ctrl+Z / Ctrl+Y** अंडू-रीडो, **Edit → Preferences** (`Ctrl+,`) — डिफ़ॉल्ट एक्सपोर्ट फ़ोल्डर, अपडेट चेक |
| **इंट्रो/आउट्रो** | File मेनू से टेम्पलेट बंडल (जहाँ कैटलॉग उपलब्ध हो) |

विस्तार से मॉड्यूल और सिग्नल फ़्लो: **[map.md](map.md)**  
फेज़-वाइज़ टास्क लिस्ट: **[plan.md](plan.md)**

---

## पहली बार कैसे चलाएँ (venv + packages)

**बिल्ड (जैसे PyInstaller .exe) करने से पहले** यह ज़रूर करें: वर्चुअल एनवायरमेंट बनाएँ, `requirements.txt` इंस्टॉल करें, और `python main.py` से ऐप चला कर देखें। तभी पता चलेगा कि सब ठीक है।

### 1) Python 3.12 इंस्टॉल

- [python.org](https://www.python.org/downloads/) से **Python 3.12.x** (64-bit) इंस्टॉल करें  
- इंस्टॉल के समय **“Add python.exe to PATH”** टिक करें (अगर विकल्प हो)

### 2) प्रोजेक्ट फ़ोल्डर में जाएँ

```powershell
git clone https://github.com/HunterisLive-1/ghost-video-editor.git
cd ghost-video-editor
```

(अपना असली पाथ जहाँ भी repo है, वही लें।)

### 3) venv बनाएँ (Python 3.12 से)

Windows पर अक्सर यह काम करता है:

```powershell
py -3.12 -m venv .venv
```

अगर `py` नहीं है तो:

```powershell
python -m venv .venv
```

(ज़रूरी है कि `python` वर्ज़न 3.12 हो — `python --version` से चेक करें।)

### 4) venv चालू करें

```powershell
.\.venv\Scripts\Activate.ps1
```

PowerShell में execution policy error आए तो एक बार (एडमिन या current user):

```powershell
Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser
```

### 5) पैकेज इंस्टॉल करें

```powershell
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 6) VLC (प्रीव्यू के लिए)

- [VLC 64-bit](https://www.videolan.org/vlc/) इंस्टॉल करें  
- Python जिस बिटनेस (64-bit) का है, VLC भी वही हो — वरना प्रीव्यू बंद रह सकता है, बाकी एडिटर चल सकता है।

### 7) `.env` (AI / Stock चाहिए तो)

```powershell
copy .env.example .env
```

फिर `.env` में `GEMINI_API_KEY=` भरें। Stock के लिए `PEXELS_API_KEY` / `PIXABAY_API_KEY` वैकल्पिक।

### 8) ऐप चलाएँ

```powershell
python main.py
```

यह स्टेप **बिल्ड से पहले का स्मोक टेस्ट** है: अगर यहाँ सब ठीक, तब PyInstaller / distrib पर जाना सही रहता है।

---

## दैनिक उपयोग — छोटी सूची

1. **नीचे के टूल** — Mixer, Keyframes, Color, Text **टाइमलाइन के नीचे एक टैब बार** में हैं; एक समय पर एक टैब — ऊँचाई कम।  
2. **Maya चैट** — **Chat with Maya** → पैनल दाएँ। Maya **आपकी भाषा में** जवाब देगी (English / Hindi / Hinglish)। **Transcribe language** से Whisper को एक भाषा पर लॉक करें (मिक्स ट्रांसक्रिप्ट कम होगा) — **Auto** तभी जब क्लिप सचमुच बहुभाषी हो।  
3. **मीडिया जोड़ें** — Local या Stock टैब; टाइमलाइन पर ड्रॉप / डबल-क्लिक।  
4. **प्लेहेड** — टाइमलाइन / प्रीव्यू से सीक; **Space** प्ले/पॉज़।  
5. **क्लिप** — राइट-क्लिक: स्प्लिट, स्पीड, इफ़ेक्ट्स, एक्सपोर्ट ट्रिम, आदि।  
6. **एक्सपोर्ट** — **File → Export Settings**; **Export with Settings** / बैच / मर्ज।  
7. **प्रेफ़रेंस** — **Edit → Preferences…** (`Ctrl+,`)।  
8. **अंडू** — **Ctrl+Z** / **Ctrl+Y** / **Ctrl+Shift+Z**।

---

## बिल्ड (PyInstaller) — संक्षिप्त

- स्क्रिप्ट: **`scripts/build_pyinstaller.ps1`**
- `requirements.txt` में `PyInstaller` समेत सब dependencies हैं
- **पहले venv में `pip install -r requirements.txt` + `python main.py` सफल हो, फिर बिल्ड करें**

---

## मदद / लॉग

- रनटाइम लॉग: **`logs/ghost.log`**  
- क्रैश पर कॉपी: **`logs/crash-....log`** (ऐप कभी-कभी डायलॉग में पाथ दिखाता है)

---

*अंतिम अपडेट: project के `map.md` changelog के साथ मेल खाने के लिए समय-समय पर देखें।*
