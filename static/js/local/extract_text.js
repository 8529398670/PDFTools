// Extract text, in the browser: app/actions/extract_text.py.
const LocalExtractText = {
  DEFAULTS: { pages: "all" , page_marks: true },

  async run( qpdf , source , work , options , hooks , sourceName ) {
    options = Object.assign( {} , this.DEFAULTS , options );
    hooks.progress( 0 , "" );
    const chosen = LocalPages.parse( options.pages , LocalSplit.pageCount( qpdf , source ) );
    const read = LocalText.reader( LocalText.load( qpdf , source ) );
    const parts = [];
    let found = 0;
    chosen.forEach( ( index , at ) => {
      const text = read( index );
      found += Array.from( text ).length;
      parts.push( ( at > 0 ? "\n" : "" ) + ( options.page_marks ? "--- Page " + ( index + 1 ) + " ---\n" : "" ) + text + "\n" );
      hooks.progress( ( at + 1 ) / chosen.length * 0.99 , "" );
    } );
    if ( !found ) throw new Error( "no_text" );
    const target = work + "/" + ( hooks.prefix || "" ) + "text.txt";
    await qpdf.prepare( target );
    qpdf.write( target , parts.join( "" ) );
    const name = LocalPages.stem( sourceName ) + ".txt";
    await hooks.output( name , target , { pages: chosen.length , first_page: chosen[ 0 ] + 1 , last_page: chosen[ chosen.length - 1 ] + 1 , title: "" } );
    hooks.progress( 1 , name );
    return { pages: chosen.length , characters: found };
  },
};

if ( typeof module !== "undefined" && module.exports ) module.exports = { LocalExtractText };
