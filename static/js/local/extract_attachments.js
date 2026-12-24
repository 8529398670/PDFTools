// Extract attachments, in the browser: app/actions/extract_attachments.py.
const LocalAttachments = {
  NAME_MAX: 120,

  fileName( said , number , taken ) {
    const last = said.split( /[/\\]/ ).pop().replace( /[\x00-\x1f/\\:*?"<>|]+/g , " " ).replace( /^[ .]+|[ .]+$/g , "" );
    const name = Array.from( last ).slice( -this.NAME_MAX ).join( "" ) || "attachment " + number;
    const dot = name.lastIndexOf( "." );
    let unique = name;
    for ( let again = 2 ; taken.has( unique.toLowerCase() ) ; again++ ) {
      unique = dot > 0 ? name.slice( 0 , dot ) + " (" + again + ")" + name.slice( dot ) : name + " (" + again + ")";
    }
    taken.add( unique.toLowerCase() );
    return unique;
  },

  async run( qpdf , source , work , options , hooks ) {
    hooks.progress( 0 , "" );
    const pdf = LocalDrawing.open( qpdf , source );
    const said = new Map();
    for ( const holder of LocalDrawing.dictionaries( pdf ) ) {
      const files = pdf.get( holder , "/EF" );
      if ( !LocalDrawing.isDict( files ) ) continue;
      const ref = files[ "/UF" ] !== undefined ? files[ "/UF" ] : files[ "/F" ];
      if ( !pdf.isStream( ref ) || said.has( ref ) ) continue;
      const name = pdf.get( holder , "/UF" ) !== null ? pdf.get( holder , "/UF" ) : pdf.get( holder , "/F" );
      said.set( ref , WmPdf.text( name ) );
    }
    const taken = new Set();
    const refs = Array.from( said.keys() );
    await LocalDrawing.streams( qpdf , source , pdf , refs , "generalized" , async ( ref , data , dict ) => {
      if ( dict[ "/Filter" ] != null ) return;
      const number = refs.indexOf( ref ) + 1;
      const name = this.fileName( said.get( ref ) , number , taken );
      const target = work + "/" + ( hooks.prefix || "" ) + "attachment-" + number;
      await qpdf.prepare( target );
      qpdf.write( target , data );
      await hooks.output( name , target , { pages: 0 , first_page: 0 , last_page: 0 , title: "" } );
      hooks.progress( number / refs.length , name );
    } );
    if ( !taken.size ) throw new Error( "no_attachments" );
    hooks.progress( 1 , "" );
    return { files: taken.size };
  },
};

if ( typeof module !== "undefined" && module.exports ) module.exports = { LocalAttachments };
