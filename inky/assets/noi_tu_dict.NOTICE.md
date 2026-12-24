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
- Bổ sung 2026-12-24 (+5.072 từ, 67.406 → 72.478) bằng đối chiếu chéo
  nhiều nguồn, chỉ nhận từ có ít nhất 2 nguồn xác nhận hoặc nằm trong
  list game/Wiktionary đã tuyển chọn, sau khi loại blacklist, mảnh câu
  chứa hư từ và tên riêng/địa danh rõ ràng:
  - `tudien.txt` từ https://github.com/luongvantam/Vietnamese-Word-Chain-Dict,
    giấy phép MIT.
  - `du_lieu/tu_dien.json` (mục `hop_le_chuan`) và `du_lieu/von_tu_may.txt`
    từ https://github.com/banhmi-collab/noi-tu-tieng-viet, trích từ
    Wiktionary tiếng Việt, CC BY-SA 4.0.
  - `words/words.txt` (trừ `words/blacklist.txt`) từ
    https://github.com/anhxuanpham/botnoitu — repo không ghi giấy phép,
    chỉ lấy danh sách từ ghép tiếng Việt làm dữ kiện từ vựng.
  - `data/official-words.txt` / `accepted-words.txt` của bot Phở Bò
    (https://github.com/vokhoi220808/discord-noi-tu và
    https://github.com/lvdat/phobo-contribute-words) — repo không ghi
    giấy phép, chỉ lấy danh sách từ đóng góp của cộng đồng.
  - `autocorrect-phrases.txt` từ https://github.com/tuanlongsav/vkey,
    dữ liệu CC BY-SA 4.0 (hợp nhất undertheseanlp/dictionary GPL-3.0,
    Wiktionary CC BY-SA 4.0 và collocation trích Wikipedia tiếng Việt
    CC BY-SA 4.0) — chỉ dùng làm nguồn đối chiếu chéo.
  - `data/dictionary.json` của VNTK (https://github.com/vntk/dictionary),
    giấy phép MIT.
  Nguồn đã kiểm tra nhưng không thêm từ mới vì kho hiện tại đã bao phủ:
  undertheseanlp/dictionary (Hồ Ngọc Đức + tudientv + Wiktionary, GPL-3.0),
  phuc16/wordchain-bot `words_vi.txt`.

Chỉ giữ cụm đúng 2 âm tiết tiếng Việt viết thường, bỏ tên riêng, từ chứa
ký tự lạ/nước ngoài và mục hỏng; âm tiết được đối chiếu với danh sách âm
tiết tiếng Việt của Hunspell vi_VN. Từ đã kiểm chứng trong game giữ ở đầu
mỗi nhóm. Từ trong wordlist chưa chắc được bot Neko trong game chấp nhận hết.

Kho nối từ tiếng Anh `english_words.txt.gz` (~315k từ, lọc 3–12 chữ cái)
từ danh sách words_alpha của dwyl/english-words
(https://github.com/dwyl/english-words).

- Bổ sung 2026-12-24 đợt 2 (72.480 → 92.195 từ): bigram 2 âm tiết trích
  từ Wikipedia tiếng Việt (wikimedia/wikipedia 20231101.vi, 2 shard,
  ~644k bài; nội dung CC BY-SA 4.0), chỉ nhận cụm tần suất >=5, PMI >=2.5,
  hai âm đều là âm tiếng Việt đã biết, loại hư từ đầu/cuối và cụm viết hoa
  giữa câu (tên riêng); cộng wordlist nối từ TuVung.txt
  (PhamHuynhAnh16/Bot_Noi_Tu_Viet_Nam_Discord,
  khanhdocnope/noi-tu-tieng-viet MIT), duyet/vietnamese-wordlist (GPL-2.0),
  nvc77/noi-tu-tieng-viet, autocorrect-phrases của tuanlongsav/vkey
  (CC BY-SA 4.0) và đầu mục viết thường của Từ điển Tiếng Việt
  star_vietviet trong catusf/tudien (CC0-1.0).
- Bổ sung 2026-12-24 đợt 3 (92.195 → 153.421 từ, +61.517 cụm mới,
  xoá 291 mục rác rõ ràng kiểu nấm a/kim ki/cụm chữ cái Latin):
  bigram 2 âm tiết từ toàn bộ 4 shard Wikipedia tiếng Việt
  (wikimedia/wikipedia 20231101.vi, ~205 triệu token; nội dung
  CC BY-SA 4.0), nhận tần suất >=8 và PMI >=2.6 hoặc tần suất >=5 và
  PMI >=3.4; cộng corpus báo Dân Trí trích từ dataset
  tmnam20/Vietnamese-News trên Hugging Face (~22,7 triệu token, 1 shard),
  nhận tần suất >=8 và PMI >=2.4 hoặc tần suất >=5 và PMI >=3.2;
  cụm xuất hiện ở cả hai corpus (mỗi bên >=4 lần, PMI >=2.0) và từ láy
  đôi xuất hiện >=3 lần cũng được nhận. Hai âm đều phải là âm tiếng Việt
  đã biết, loại hư từ/đại từ/số lượng đầu-cuối, đầu cụm trừu tượng
  (sự/thể/loại/việc...), âm ngoại lai và cụm viết hoa giữa câu
  (tên riêng) trên 50% số lần xuất hiện. Leipzig corpora không tải được
  (máy chủ không phản hồi) nên không dùng.
- Bổ sung 2026-12-24 đợt 4 (153.421 → 154.986 từ, +1.565 cụm,
  vẫn 6.547 âm đầu): cụm hai tiếng phổ thông thân thể/đời thường bị
  thiếu do ngưỡng tần suất corpus (não đầu, não tàn, não chết, đầu đau,
  mắt khô, tay đau, chân mỏi, cơm phần, áo xinh, quần jean, phòng ngủ,
  trường học, lớp học...), rà soát thủ công chỉ thêm cụm có nghĩa thật.
