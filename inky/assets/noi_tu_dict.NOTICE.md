# Nguồn từ điển nối từ

`noi_tu_dict.json` gồm:
- Từ Mus/Kou học được khi chơi thật và bảng bẫy đã kiểm chứng trong game.
- Cụm 2 âm tiết lọc từ dataset `anusoft/konjac-dictionaries` trên Hugging Face
  (https://huggingface.co/datasets/anusoft/konjac-dictionaries), giấy phép
  CC BY-SA 4.0. Dataset đó trích từ Wiktionary (bản tiếng Anh) qua
  Wiktextract/kaikki.org (https://kaikki.org/dictionary/rawdata.html);
  nội dung Wiktionary thuộc về các cộng tác viên Wiktionary, giấy phép
  CC BY-SA 4.0 (https://creativecommons.org/licenses/by-sa/4.0/).

- Cụm 2 âm tiết lọc từ `Viet74K.txt` của dự án VNTK
  (https://github.com/vntk/dictionary), giấy phép MIT.
- Headword 2 âm tiết lọc từ Wiktionary tiếng Việt qua Kaikki.org
  (https://kaikki.org/dictionary/Vietnamese/), nội dung Wiktionary thuộc
  về các cộng tác viên Wiktionary, giấy phép CC BY-SA 4.0.

- Danh sách `words/words.txt` từ https://github.com/NNBnh/noi-tu,
  giấy phép GPL-3.0.
- `wordPairs.json` và `customWords.json` từ
  https://github.com/minhqnd/Noi-Tu-Discord, giấy phép MIT,
  Copyright (c) 2023 Quang Minh.

Chỉ giữ cụm đúng 2 âm tiết tiếng Việt viết thường, bỏ tên riêng, từ chứa
ký tự lạ/nước ngoài và mục hỏng; âm tiết được đối chiếu với danh sách âm
tiết tiếng Việt của Hunspell vi_VN. Từ đã kiểm chứng trong game giữ ở đầu
mỗi nhóm. Từ trong wordlist chưa chắc được bot Neko trong game chấp nhận hết.

Kho nối từ tiếng Anh `english_words.txt.gz` (~315k từ, lọc 3–12 chữ cái)
từ danh sách words_alpha của dwyl/english-words
(https://github.com/dwyl/english-words).
