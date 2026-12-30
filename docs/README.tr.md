# Loomboard

**Küçük donanım ekipleri için, kendi sunucunda çalışan proje panosu: sohbet, işler, parçalar, kararlar ve ortak kablo şeması tek yerde; içinde Claude çalışır.**

[English](../README.md) · Türkçe · [Deutsch](README.de.md) · [Español](README.es.md) · [Français](README.fr.md)

![Sohbet, Claude ve ortak çizim](images/hero.png)

Her konuşmanın alınacak bir parçaya, yapılacak bir işe ya da çekilecek bir kabloya dönüştüğü projeler için yazıldı: otomobil elektroniği, motor dönüşümü, ev yapımı makineler, küçük ürün ekipleri. İki kişi aynı şemayı aynı anda çizebilir, sohbetteki bir mesaj tek tıkla karara ya da işe dönüşür, Claude istenince cevap verir, panoya kaydeder ve şema çizer.

> **Claude API anahtarı zorunludur.** Loomboard Anthropic'in Claude API'si üzerine kuruludur ve başka hiçbir servisle konuşmaz. Geçerli bir anahtar yoksa uygulama açılmaz, kilit ekranı gösterir.

## Neden var

Bir arkadaşımla 1986 model bir Mercedes W124'ün elektroniğini baştan kuruyoruz: CAN üzerinde yeni bir gövde beyni ve rusEFI ile çalışan bir motor. Kararlarımız bir sohbet uygulamasında, parçalar bir tabloda, tesisat kâğıt üstündeydi ve hiçbiri birbirini tutmuyordu. Loomboard bunların hepsinin bir arada durduğu tek sayfa olarak başladı, sonra büyüdü. `examples/` içindeki örnek proje o araba.

## Özellikler

| | |
|---|---|
| **Sohbet** | Canlı mesajlaşma, fotoğraf, cevapla, tepki, sabit mesaj, tıklanabilir bağlantı, mesajı karara, işe ya da nota çevirme |
| **Claude** | "Claude cevap versin" ya da `@claude`: akan cevap, panoya kayıt, şema çizme, fotoğraf okuma, isteğe bağlı web araması, kişi başı ve toplam aylık harcama sınırı |
| **İşler** | Dört sütunlu pano, sürükle-bırak, öncelik, son tarih, kontrol listesi, sorumlu, atama ve son gün bildirimi |
| **Parçalar** | Durum (alınacak, sipariş, elde, takılı), firma, parça kodu, birim fiyat, toplam maliyet, datasheet bağlantısı, Excel / CSV / KiCad BOM içe aktarma, CSV dışa aktarma |
| **Kararlar ve notlar** | Nedenleriyle kararlar, kayıtlar arası ilişki, her kayda not |
| **Çizim** | Ortak kablo şeması: 40'tan fazla sembol, pinli kutular ve soketler, kendiliğinden yol bulan renkli kablolar, kesit ve uzunluk, sürümler, ortak sembol kütüphanesi, PNG / SVG / PDF |
| **Tesisat çıktıları** | Kablo listesi (nereden nereye), kesim listesi, soket pin tablosu, boşta pin denetimi, çizimden parça listesi |
| **Diğer** | Bütün projelerde arama (Ctrl+K), alt projeler, kim ne yaptı geçmişi, telefona kurulum (PWA), bildirim, açık ve koyu tema |
| **Diller** | English, Türkçe, Deutsch, Español, Français: herkes kendi dilini seçer; Claude o dilde cevap verir |

<table>
<tr>
<td width="50%"><img src="images/wire-list.png" alt=""><br><sub>Çizimden kablo listesi, kesim listesi ve denetim</sub></td>
<td width="50%"><img src="images/tasks.png" alt=""><br><sub>İşler: öncelik, kontrol listesi, sürükle-bırak</sub></td>
</tr>
<tr>
<td><img src="images/parts.png" alt=""><br><sub>Parçalar: durum, fiyat, toplam</sub></td>
<td><img src="images/search.png" alt=""><br><sub>Ctrl+K: mesaj, iş, parça, çizim</sub></td>
</tr>
</table>

## Hızlı başlangıç

Gerekenler: Docker ve Compose, bir alan adı, bir Google OAuth istemcisi ve bir [Claude API anahtarı](https://console.anthropic.com).

```sh
cp .env.example .env && chmod 600 .env     # doldur: alan adı, veritabanı parolası, Google, Claude
docker compose up -d --build
docker compose exec app python -m app.admin add-user YOU@EXAMPLE.COM "Your Name" --admin
```

İsteğe bağlı: etrafa bakmak için örnek projeyi (1986 Mercedes W124 gövde elektroniği) yükle:

```sh
docker compose exec -T app python -m app.admin import - --owner YOU@EXAMPLE.COM < examples/w124.json
```

- **Giriş** yalnız Google ile (OpenID Connect) ve yalnız izin listesindeki e-postalarla; listeyi yönetici uygulamanın içinden tutar. Google Cloud > APIs & Services > Credentials altında OAuth istemcisi (Web application) aç; dönüş adresi `https://ALAN_ADIN/auth/google/callback`.
- **Sertifika:** `TLS_MODE=local` kendinden imzalı sertifika verir (tarayıcı uyarır). Gerçek sertifika için `TLS_MODE=cloudflare` ve yalnız o alanda DNS düzenleme yetkili `CLOUDFLARE_API_TOKEN` (Let's Encrypt, DNS-01; port açmak gerekmez).
- **Claude:** `ANTHROPIC_API_KEY` zorunlu. `CLAUDE_MODEL` modeli, `CLAUDE_USER_USD` ve `CLAUDE_TOTAL_USD` kişi başı ve toplam aylık sınırı (dolar) belirler.
- `.env` değişince `docker compose up -d` çalıştır (`restart` yeni değerleri okumaz).

### İnternete açmak

Önerilen yol Cloudflare Tunnel: modemde ya da güvenlik duvarında port açılmaz.

1. Cloudflare Zero Trust > Networks > Tunnels: tünel aç, servis adresi `http://app:8000` olan bir "public hostname" ekle.
2. `.env` içine `TUNNEL_TOKEN=...` ve `COMPOSE_PROFILES=tunnel` yaz, sonra `docker compose up -d`.

### Telefon ve bildirim

Android / Chrome: menüden "Ana ekrana ekle". iPhone / iPad: Safari > Paylaş > "Ana Ekrana Ekle". Bildirim, sol alttaki zil düğmesiyle cihaz başına açılır.

## Yedek

`backup` servisi her gece 03:00'te veritabanını `BACKUP_DIR` içine alır, geri yükleyip satır sayılarını karşılaştırır; fotoğraflar yanına arşivlenir. `BACKUP_DAYS` günden eskiler silinir. Yedekler sunucuyla aynı diskte durur; klasörü düzenli olarak başka bir yere kopyala. Geri yükleme komutları [İngilizce README](../README.md#backups) içinde.

## Güvenlik

- Parola yok: giriş yalnız Google (OpenID Connect; `state`, `nonce`, PKCE, `email_verified`) ve izin listesiyle.
- Oturum çerezi `__Host-`, HttpOnly, Secure, SameSite=Lax; sunucuda yalnız özeti saklanır.
- Her proje ucunda üyelik denetimi; üye olmayan projenin varlığını bile öğrenemez.
- Sıkı CSP; kullanıcı ve model metni hiçbir zaman HTML olarak basılmaz; her yazma isteğinde ve WebSocket'te kaynak (Origin) denetimi.
- Adres başına istek sınırı, istek gövdesi sınırı, HSTS.
- Claude yalnız sunucudan, sunucudaki anahtarla çağrılır; anahtar tarayıcıya gitmez.

Açık bulursan lütfen herkese açık bir kayıt açmadan önce depo sahibine özelden yaz.

## Geliştirme

```sh
./test.sh              # birim testleri ve iki kullanıcılı tarayıcı testi; canlı veriye dokunmaz
OUT=dir ./test.sh      # ekran görüntülerini de klasöre yazar
```

Testler gerçek Claude API'sine gitmez. Kodun yapısı [İngilizce README](../README.md#development) içinde anlatılıyor. Proje Türkçe başladı: adres yolları (URL), öğe kimlikleri ve saklanan birkaç kod hâlâ Türkçedir, geri kalan her şey İngilizcedir.

### Dil eklemek

`web/locales/tr.json` ve `server/app/locales/tr.json` dosyalarını kendi dil kodunla kopyala, değerleri çevir ve kodu `web/js/i18n.js` ile `server/app/i18n.py` içindeki `LANGS` listesine ekle.

İngilizce ve Türkçe dışındaki çevirileri o dili ana dili olarak konuşan biri yazmadı. Kendi dilinde yanlış duran bir şey görürsen sözlük dosyasına düzeltme göndermen çok makbule geçer.

## Lisans

[GNU Affero General Public License v3.0](../LICENSE). Değiştirdiğin sürümü başkalarına hizmet olarak sunuyorsan kaynağını da sunmak zorundasın.

Copyright © 2026 Serhat Tunga Çalık
