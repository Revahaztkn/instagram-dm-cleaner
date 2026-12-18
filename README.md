# Instagram DM Cleaner

Seçtiğiniz tek bir Instagram sohbetinde **kendi gönderdiğiniz** mesajları bulan ve onayınızla geri alan, yalnızca bu bilgisayarda çalışan uygulama. [English below](#english)

## Başlangıç

Gerekenler: Windows 11, [Node.js](https://nodejs.org) 20.19 veya üstü, Python 3.12 (`winget install Python.Python.3.12`).

1. `install.bat` dosyasını bir kez çalıştırın.
2. `start.bat` dosyasını çalıştırın. Panel `http://127.0.0.1:8765` adresinde kendiliğinden açılır.
3. **Önce denemek isterseniz** `start-demo.bat`: aynı uygulama, örnek sohbetlerle. Instagram'a bağlanmaz.

## Kullanım

1. **Bağlantı:** Tarayıcıyı açın ve açılan Chromium penceresinde Instagram'a kendiniz giriş yapın.
2. **Sohbetler:** Listeyi getirin, bir sohbet seçin.
3. **Analiz:** Geçmiş en eskiye kadar kaydırılır ve sayılır. Hiçbir şey değişmez.
4. **Temizlik:** "Deneme" her zaman seçili gelir; mesajların menüsünde geri alma seçeneği var mı diye bakar. "Geri al" için mesaj sayısını yazarak onaylamanız gerekir.

Büyük bir sohbetten önce: Ayarlar'da sınırı 3-5 yapıp küçük bir gerçek çalıştırmayla sonucu Instagram'da gözünüzle kontrol edin.

## Tarayıcı eklentisi

`extension` klasörü aynı işi kendi Chrome veya Edge tarayıcınızda, açık oturumunuzla yapar; Python, kurulum ve ayrı giriş gerekmez. `chrome://extensions` sayfasında "Geliştirici modu"nu açın, "Paketlenmemiş öğe yükle" ile klasörü seçin, sonra Instagram'da bir sohbet açın. Mesaj metni yalnızca açık sekmenin belleğinde tutulur; eklenti ağ isteği yapmaz. `dom.js` iki sürümde ortaktır ve aynı kalmalıdır.

*Browser extension:* load the `extension` folder unpacked at `chrome://extensions` to do the same in your own browser and session.

## Nasıl korur

- Bir mesaj ancak iki bağımsız yerleşim işareti de "sizin" diyorsa işlenir; kuşkuda atlanır. Son denetim Instagram'ın menüsüdür: "Göndermeyi geri al" yoksa dokunulmaz.
- Her işlemden önce doğru sohbette olunduğu, sonra da mesajın gerçekten kalktığı iki kez doğrulanır. Doğrulanamayan sonuç "başarısız" yazılır.
- Tanınmayan pencere, sınırlama, CAPTCHA, doğrulama isteği veya art arda hata görülürse durur.
- Yerel veritabanı (`data/cleaner.db`) mesaj metni, şifre, çerez veya jeton içermez; mesajlar geri çevrilemeyen anahtarlı özetle temsil edilir. Sohbet adları ve kullanıcı adları saklanır.
- Instagram oturumunuz `data/browser-profile` klasöründedir. **Bu klasörü kimseyle paylaşmayın.** Silerseniz oturum kapanır.

## Bilinen sınırlar

- **Gerçek Instagram hesabıyla test edilmedi.** Testler, Instagram'ın bilinen sayfa yapısını taklit eden yerel bir sayfada yapıldı. Instagram yapısını değiştirirse uygulama durur ve bunu söyler; `backend/app/dom.js` güncellenmelidir.
- Otomasyon Instagram'ın kullanım koşullarına aykırı olabilir ve hesabınız geçici olarak sınırlanabilir. Uygulama otomasyon olduğunu gizlemez. Risk size aittir.
- Instagram arayüzü Türkçe veya İngilizce olmalıdır.
- Instagram'ın yüklemediği mesajlar görülemez; bu durumda geçmiş "eksik" olarak raporlanır.
- Arayüzde mesaj kimliği bulunmadığından mesajlar sıradaki yerleriyle eşleştirilir. Analizden sonra gönderilen *birebir aynı* bir mesaj eskisinin yerine geri alınabilir; toplam sayı onayladığınızı aşmaz. Sohbet değiştiyse yeniden analiz edin.
- Aynı adlı sohbetlerde seçtikten sonra kullanıcı adını kontrol edin.

## English

Finds the messages **you sent** in one chosen Instagram conversation and unsends them after you confirm. Runs only on this computer.

**Setup:** Windows 11, Node.js 20.19+, Python 3.12. Run `install.bat` once, then `start.bat`; the dashboard opens at `http://127.0.0.1:8765`. `start-demo.bat` runs the same app on sample chats without contacting Instagram. Switch language with TR/EN in the header.

**Use:** open the browser and log in yourself, load and select a conversation, analyse it, then clean up. Dry run is always the default; a real run needs the message count typed in. Start with a limit of 3-5 messages (Settings) and check the result on Instagram.

**Limits:** not tested against a live Instagram account, only against a local page that mimics its known structure. Automation may breach Instagram's terms and can get the account temporarily limited. Instagram must be in Turkish or English. Messages Instagram does not load cannot be seen, and the history is then reported as incomplete. An *identical* message sent after the analysis may be taken for the older one, though never more messages than you confirmed. `data/browser-profile` holds your session: do not share it.

## Geliştirme / Development

| | |
|---|---|
| `backend/app/dom.js` | Sayfayı okuyan tek yer / the only place that reads the page |
| `backend/app/instagram.py` | Tarayıcı eylemleri / browser actions |
| `backend/app/classifier.py`, `align.py` | Sahiplik, tür, eşleştirme / ownership, type, matching |
| `backend/app/service.py` | İşler, analiz, geri alma / jobs, analysis, unsend engine |
| `backend/app/mock_instagram.*` | Sahte sayfa (test ve demo) / mock page |
| `frontend/src/i18n/*.json` | Tüm metinler / all wording |

```powershell
.venv\Scripts\python -m pytest
```

```powershell
npm --prefix frontend test
```

`IDC_PORT` bağlantı noktasını, `IDC_DATA_DIR` veri klasörünü değiştirir. / change the port and the data folder.
