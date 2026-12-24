/* Formato de números de México, 1,234.56: sao no usa los separadores de
   Administración > Localización > Idiomas, solo el código del idioma. */
(function() {
    'use strict';
    var BC47 = Sao.i18n.BC47;
    Sao.i18n.BC47 = function(lang) {
        return lang === 'es' ? 'es-MX' : BC47(lang);
    };
}());
