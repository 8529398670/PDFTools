// Protect, in the browser: app/actions/protect.py with qpdf's --encrypt. The
// passwords never leave this device.
const LocalProtect = {
  DEFAULTS: { open_password: "" , owner_password: "" , allow_print: true , allow_copy: true , allow_edit: true },
  PASSWORD_BYTES: 127,

  async run( qpdf , source , work , options , hooks , sourceName ) {
    options = Object.assign( {} , this.DEFAULTS , options );
    hooks.progress( 0 , "" );
    const passwords = [ options.open_password , options.owner_password ];
    if ( !passwords.some( Boolean ) ) throw new Error( "password_needed" );
    if ( passwords.some( ( one ) => new TextEncoder().encode( one ).length > this.PASSWORD_BYTES ) ) throw new Error( "password_too_long" );
    if ( passwords[ 0 ] === passwords[ 1 ] ) throw new Error( "passwords_same" );
    const owner = options.owner_password
      || Array.from( crypto.getRandomValues( new Uint8Array( 32 ) ) , ( byte ) => byte.toString( 16 ).padStart( 2 , "0" ) ).join( "" );
    const pageCount = LocalSplit.pageCount( qpdf , source );
    const target = work + "/" + ( hooks.prefix || "" ) + "protected.pdf";
    await qpdf.prepare( target );
    qpdf.ok( [ source , "--encrypt" , "--user-password=" + options.open_password , "--owner-password=" + owner , "--bits=256" ,
      "--print=" + ( options.allow_print ? "full" : "none" ) , "--modify=" + ( options.allow_edit ? "all" : "none" ) ,
      "--extract=" + ( options.allow_copy ? "y" : "n" ) , "--" , "--object-streams=preserve" , target ] );
    const name = LocalPages.stem( sourceName ) + " - protected.pdf";
    await hooks.output( name , target , { pages: pageCount , first_page: 1 , last_page: pageCount , title: "" } );
    hooks.progress( 1 , name );
    return { pages: pageCount };
  },
};

if ( typeof module !== "undefined" && module.exports ) module.exports = { LocalProtect };
