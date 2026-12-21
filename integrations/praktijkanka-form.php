<?php
/**
 * praktijkanka.be -> Vision Team (anka.visionteam.be)
 *
 * Stuurt een aanmelding van het formulier "Maak een afspraak" door naar de app.
 * Gekozen psycholoog: komt meteen bij die persoon terecht (via /etc/visionteam/intake/anka.json).
 * Geen keuze: komt in "Alle" en het hele team krijgt een melding.
 *
 * Gebruik: zet dit bestand naast het script dat het formulier verwerkt en roep, NA de bestaande mail:
 *
 *     require_once __DIR__ . '/praktijkanka-form.php';
 *     anka_naar_visionteam([
 *         'naam'        => $_POST['naam'],          // "Uw naam"
 *         'email'       => $_POST['email'],         // "Email"
 *         'gsm'         => $_POST['gsm'],           // "Gsm"
 *         'psycholoog'  => $_POST['psycholoog'],    // "Selecteer psycholoog" (de naam zoals in de lijst)
 *         'hulpvraag'   => $_POST['hulpvraag'],     // "Beschrijving van uw hulpvraag"
 *     ]);
 *
 * Pas de $_POST-namen aan aan de echte name="..." van de velden. Lukt het doorsturen niet, dan
 * gaat het formulier gewoon verder (de mail is al verstuurd); de fout staat in de PHP-log.
 *
 * De sleutel staat niet in dit bestand en nooit in de browser: hij wordt op de server gelezen uit
 * /etc/visionteam/keys/anka-site.key (maken met: sudo bash /opt/visionteam/scripts/intake-key.sh anka site).
 */

function anka_naar_visionteam(array $f): bool
{
    $keyFile = '/etc/visionteam/keys/anka-site.key';
    $key = is_readable($keyFile) ? trim((string) file_get_contents($keyFile)) : '';
    if ($key === '') {
        error_log('anka_naar_visionteam: geen sleutel in ' . $keyFile);
        return false;
    }

    $clean = fn($v, $max) => mb_substr(trim(strip_tags((string) ($v ?? ''))), 0, $max);
    $payload = [
        'full_name'    => $clean($f['naam'] ?? '', 120),
        'email'        => filter_var(trim((string) ($f['email'] ?? '')), FILTER_VALIDATE_EMAIL) ?: null,
        'phone'        => $clean($f['gsm'] ?? '', 40) ?: null,
        'psychologist' => $clean($f['psycholoog'] ?? '', 120) ?: null,
        'message'      => $clean($f['hulpvraag'] ?? '', 4000) ?: null,
        'external_ref' => 'site-' . bin2hex(random_bytes(6)),
    ];
    if (mb_strlen($payload['full_name']) < 2 || (!$payload['email'] && !$payload['phone'])) {
        error_log('anka_naar_visionteam: naam of contact ontbreekt, niet doorgestuurd');
        return false;
    }

    $ch = curl_init('https://anka.visionteam.be/api/intake/site');
    curl_setopt_array($ch, [
        CURLOPT_POST           => true,
        CURLOPT_HTTPHEADER     => ['Content-Type: application/json', 'X-Api-Key: ' . $key],
        CURLOPT_POSTFIELDS     => json_encode($payload, JSON_UNESCAPED_UNICODE),
        CURLOPT_RETURNTRANSFER => true,
        CURLOPT_CONNECTTIMEOUT => 3,
        CURLOPT_TIMEOUT        => 6,
    ]);
    $body = curl_exec($ch);
    $code = (int) curl_getinfo($ch, CURLINFO_HTTP_CODE);
    $err  = curl_error($ch);
    curl_close($ch);

    if ($code !== 200) {
        error_log("anka_naar_visionteam: HTTP $code $err " . substr((string) $body, 0, 200));
        return false;
    }
    return true;
}
