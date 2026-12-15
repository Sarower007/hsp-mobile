# উপবৃত্তি — মোবাইল স্ক্যান

HSP-MIS উপবৃত্তির কাগজের ফরম মোবাইলে ছবি তুললে কম্পিউটারের Chrome এক্সটেনশন হাতের লেখা পড়ে ফরম ভরে দেয়।

- **index.html** — মোবাইলের পাতা। কম্পিউটারের এক্সটেনশনের QR কোড স্ক্যান করলে খোলে; QR ছাড়া খুললে শুরু করার নিয়ম দেখায়।
- **HSP-Upobritti-Extension.zip** — Chrome এক্সটেনশন। zip খুলে `chrome://extensions` → Developer mode → Load unpacked।

চালু করা: GitHub-এ **Settings → Pages → Branch: main, / (root)**, অথবা Vercel-এ এই repo import (Framework: Other)।
পাওয়া ঠিকানাটা এক্সটেনশনের **⚙ সেটিংস → মোবাইলের পাতার ঠিকানা**-য় দিন।

ছবি সরাসরি মোবাইল থেকে কম্পিউটারে যায় (WebRTC); এই সাইটে কিছু জমা থাকে না।

## olmOCR ক্যামেরা (নতুন)

**olmocr-camera/** — মোবাইলের ক্যামেরায় ছবি তুললে কম্পিউটারে [olmOCR](https://github.com/allenai/olmocr) দিয়ে পড়ে JSON বানায়। নিয়ম: [olmocr-camera/README.md](olmocr-camera/README.md)।
