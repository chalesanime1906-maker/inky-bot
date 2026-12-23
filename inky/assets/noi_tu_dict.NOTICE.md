# Nguồn từ điển nối từ

`noi_tu_dict.json` gồm:
- Từ Mus/Kou học được khi chơi thật và bảng bẫy đã kiểm chứng trong game.
- Cụm 2 âm tiết lọc từ dataset `anusoft/konjac-dictionaries` trên Hugging Face
  (https://huggingface.co/datasets/anusoft/konjac-dictionaries), giấy phép
  CC BY-SA 4.0. Dataset đó trích từ Wiktionary (bản tiếng Anh) qua
  Wiktextract/kaikki.org (https://kaikki.org/dictionary/rawdata.html);
  nội dung Wiktionary thuộc về các cộng tác viên Wiktionary, giấy phép
  CC BY-SA 4.0 (https://creativecommons.org/licenses/by-sa/4.0/).

Chỉ giữ cụm đúng 2 âm tiết tiếng Việt viết thường, bỏ tên riêng, từ chứa
ký tự lạ/nước ngoài và mục hỏng. Từ trong wordlist chưa chắc được bot
Neko trong game chấp nhận hết.
