# Vision Team

Agenda, aanmeldingen en teamchat voor groepspraktijken. Een initiatief van Vision Tree.

Tek kod, tek build, tüm müşteriler. Her praktijk kendi adresiyle açılır (`anka.visionteam.be`, `demo.visionteam.be`, ...).
Uygulama açılışta `/api/brand`'e sorar: "bu adres hangi praktijk?" ve o praktijkin adı, logosu ve renkleriyle görünür.
Telefona kurulan uygulama (PWA) da praktijkin adını ve ikonunu alır.

```
web/        uygulama (Alpine.js, PWA). Bir kez build edilir, her praktijkin klasörüne kopyalanır
api/        FastAPI backend (tüm praktijkler için tek servis, praktijki Host başlığından tanır)
sql/        veritabanı migration'ları (001, 002, ...), sırayla ve bir kez uygulanır
brands/     hazır marka setleri: anka/, visionteam/ (theme.json + logo/mark/ikonlar)
landing/    visionteam.be ana sayfası
scripts/    server-init.sh, deploy.sh, new-tenant.sh, landing.sh, cli.sh, backup.sh, build.py
server/     Apache şablonları, systemd servisi, cron, env örneği
```

## Sunucuda yerleşim

| Ne | Nerede |
|---|---|
| Kod (bu repo) | `/opt/visionteam` |
| Ayarlar (DB şifresi, SMTP, push anahtarı) | `/etc/visionteam/visionteam.env` (root:www-data, 640) |
| Praktijk listesi (deploy bunlara kopyalar) | `/etc/visionteam/sites` |
| Uygulama dosyaları | `/var/www/<domain>/public_html` |
| Yüklenen fotoğraflar, marka görselleri | `/var/lib/visionteam/uploads`, `/var/lib/visionteam/brands/<slug>` |
| API servisi | `visionteam-api` (uvicorn, 127.0.0.1:8010, www-data) |
| Yedekler | `/var/backups/visionteam` (her gece, 14 gün) |

## 1. İlk kurulum (bir kez)

DNS: `visionteam.be`, `demo.visionteam.be`, `anka.visionteam.be` (veya `*.visionteam.be`) sunucunun IP'sine A kaydı.

```bash
git clone https://github.com/askanhan/visionteam.git /opt/visionteam
sudo bash /opt/visionteam/scripts/server-init.sh
```

Script şunları yapar: paketler ve Apache modülleri, klasörler, Python venv, `visionteam` veritabanı ve kullanıcısı
(rastgele şifre, sadece env dosyasında), env dosyası, web push anahtarları, tablolar, systemd servisi, gece işleri, ilk deploy.
MySQL root şifre istiyorsa: `--mysql "mysql -uroot -pSIFRE"`.

Sonra env dosyasına sertifika uyarıları için e-postanı yaz (Let's Encrypt buna yazar), e-posta bildirimleri için de SMTP'yi:

```bash
sudo nano /etc/visionteam/visionteam.env     # CERTBOT_EMAIL=..., SMTP_HOST/USER/PASSWORD/FROM
sudo systemctl restart visionteam-api
```

## 2. Ana sayfa, demo ve Anka

```bash
cd /opt/visionteam
sudo bash scripts/landing.sh visionteam.be

sudo bash scripts/new-tenant.sh --demo --slug demo --name "Demo Groepspraktijk" --short "Demo Praktijk" \
     --domain demo.visionteam.be --brand-dir brands/visionteam

sudo bash scripts/new-tenant.sh --slug anka --name "Groepspraktijk Anka" --short "Praktijk Anka" \
     --domain anka.visionteam.be --brand-dir brands/anka \
     --admin-user KULLANICI --admin-name "AD SOYAD" --admin-email EPOSTA
```

Her `new-tenant` çalıştığında: praktijk veritabanına girer (3 oda, 8-12 / 12-16 / 16-20 veya 17-21 blokları,
site/telefon/manuel kaynakları), marka görselleri kurulur, uygulama `/var/www/<domain>/public_html`'e kopyalanır,
Apache dosyası yazılır, Let's Encrypt sertifikası alınır. Admin için geçici şifre ekrana bir kez yazılır;
ilk girişte uygulama yeni şifre ister. Diğer kullanıcıları admin uygulamadan ekler (Instellingen > Beheer).

Senin elle yaptığın vhost dosyaları varsa script bunları `<domain>.conf.before-visionteam` olarak saklar ve
kendi dosyasını yazar. Apache'yi kendin yönetmek istersen `--no-vhost` ekle; şablon `server/apache/app.conf.tpl`.

**Demo** tamamen tarayıcıda çalışır (voorbeelddata, giriş: `demo-admin` veya `demo-psy`, şifre `demo`).
Hiçbir şey kaydedilmez, sunucuda hesap yoktur, herkes rahatça deneyebilir.

## 3. Yeni müşteri

```bash
sudo bash /opt/visionteam/scripts/new-tenant.sh --slug delinde --name "Groepspraktijk De Linde" --short "De Linde" \
     --domain delinde.visionteam.be --color "#7a3e8e" \
     --admin-user eva --admin-name "Eva Peeters" --admin-email EPOSTA
```

- Sadece `--color` verirsen renk paleti, baş harflerle bir logo ve tüm uygulama ikonları otomatik üretilir.
- Kendi logosu varsa: `brands/<slug>/` klasörü aç, içine `theme.json`, `logo.png` (yatay), `mark.png` (kare veya dikey)
  koy (`brands/anka` örnek), `--brand-dir brands/<slug>` ile ver. Eksik ikonlar mark'tan üretilir.
- Kendi alan adı da isterse `--domain` iki kez: `--domain delinde.visionteam.be --domain agenda.delinde.be`
  (müşteri kendi DNS'inde A kaydı açar).
- Oda ve akşam blokları: `--rooms "Kamer 1,Kamer 2"` `--evening "17-21"`.
- Tekrar çalıştırmak güvenli: var olanı günceller, çoğaltmaz.

## 4. Güncelleme

Mac'te değişiklik → `git push`. Sunucuda:

```bash
sudo bash /opt/visionteam/scripts/deploy.sh
```

git pull, build, Python paketleri, yeni migration'lar, uygulamanın tüm praktijklere ve ana sayfaya kopyalanması,
API yeniden başlatma ve kontrol. Telefonlar yeni sürümü bir sonraki açılışta alır.

## Documenten

Her praktijkin kendi dosya alanı: iç içe klasörler, renkli tag'ler (tag'e basınca tüm klasörlerdeki belgeler gelir),
ada, tarihe veya türe göre sıralama. Dosya başına en fazla 15 MB (`DOC_MAX_MB`); sadece PDF, Word, Excel, PowerPoint,
OpenDocument, RTF, TXT, CSV ve fotoğraf (dosyanın ilk baytları da kontrol edilir). Dosyalar web klasörünün dışında,
`/var/lib/visionteam/uploads/<praktijk>/docs/` altında durur ve sadece o praktijkin giriş yapmış üyelerine verilir.
Belgeler kişiseldir: klasörler, tag'ler ve dosyalar sadece sahibine listelenir ve verilir; meslektaşlar ve beheerder'ler
de göremez (başkasının belgesi için API "bulunamadı" döner). Demo praktijkte belge eklemek, değiştirmek veya silmek
sunucu tarafında da kapalıdır; demo sadece tarayıcıdaki örnek belgeleri gösterir.

## Website formundan aanmelding (praktijkanka.be)

Formdan gelen aanmelding `POST /api/intake/site` ile (başlıkta `X-Api-Key`) uygulamaya düşer:
psikolog seçilmişse doğrudan ona atanır ("Mijn"), seçilmemişse "Alle"de kalır ve tüm ekip bildirim alır.

- **Bağlantı dosyası:** `/etc/visionteam/intake/anka.json`. Websitedeki isim → Vision Team kullanıcı adı. Ekip
  değiştikçe sadece bu dosyayı düzenle (`sudo nano ...`), yeniden başlatma gerekmez. Kontrol:
  `sudo bash /opt/visionteam/scripts/cli.sh intake-routing --practice anka`. İlk sürümü deploy repodaki
  `server/intake/anka.json`'dan kopyalar ve sunucudakinin üzerine bir daha yazmaz.
- **Anahtar:** `sudo bash /opt/visionteam/scripts/intake-key.sh anka site` → `/etc/visionteam/keys/anka-site.key`.
- **Websitesi tarafı:** `integrations/praktijkanka-form.php`. Formu işleyen PHP'ye, mailden sonra bir satır eklenir.

## Günlük komutlar

```bash
sudo bash /opt/visionteam/scripts/cli.sh tenants                                    # praktijkler ve adresleri
sudo bash /opt/visionteam/scripts/cli.sh source-key --practice anka --code site     # web formu için API anahtarı
sudo bash /opt/visionteam/scripts/cli.sh set-password --practice anka --username eva
sudo bash /opt/visionteam/scripts/cli.sh brand --slug anka --color "#1d6b66"         # renk/logo değiştir
journalctl -u visionteam-api -n 50                                                    # API logları
```

Web sitesi formundan aanmelding göndermek: `POST https://anka.visionteam.be/api/intake/site`
(başlık `X-Api-Key: <anahtar>`), ayrıntılar `API.md`.

## Güvenlik özeti

bcrypt şifreler, HttpOnly + Secure + SameSite=Strict oturum çerezi (her subdomain ayrı origin, çerezler paylaşılmaz),
giriş deneme sınırı, CSRF koruması, her sorguda praktijk filtresi, fotoğraflarda EXIF/konum silme,
bildirimlerde ve e-postalarda cliënt bilgisi yok, kapalı aanmeldingler `intake_retention_days` sonra silinir,
API sadece 127.0.0.1'de ve sertleştirilmiş systemd altında, `/docs` kapalı.

## Geliştirme (Mac)

```bash
python3 scripts/build.py                  # build/web ve build/landing
cd api && pip install -r requirements.txt pytest httpx
TEST_DB_RESET=1 pytest -q                 # yerel MySQL/MariaDB'de visionteam_test oluşturur
```
