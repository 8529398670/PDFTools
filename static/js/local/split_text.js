// Split by text, in the browser: app/actions/split_text.py.
const LocalSplitText = {
  DEFAULTS: { text: "" , match_case: false },

  bareText( text , matchCase ) {
    const joined = WmText.normalize( Array.from( text ) ).filter( ( char ) => !WmPy.isspace( char ) ).join( "" );
    return matchCase ? joined : joined.toLowerCase();
  },

  async run( qpdf , source , work , options , hooks , sourceName ) {
    options = Object.assign( {} , this.DEFAULTS , options );
    hooks.progress( 0 , "" );
    const wanted = this.bareText( options.text , options.match_case );
    if ( !wanted ) throw new Error( "text_needed" );
    const pageCount = LocalSplit.pageCount( qpdf , source );
    const read = LocalText.reader( LocalText.load( qpdf , source ) );
    const found = [];
    let anyText = false;
    for ( let index = 0 ; index < pageCount ; index++ ) {
      const text = this.bareText( read( index ) , options.match_case );
      anyText = anyText || Boolean( text );
      if ( text.includes( wanted ) ) found.push( index );
      hooks.progress( 0.5 * ( index + 1 ) / pageCount , "" );
    }
    if ( !found.length ) throw new Error( anyText ? "text_not_found" : "no_text" );
    const starts = Array.from( new Set( [ 0 , ...found ] ) );
    for ( let index = 0 ; index < starts.length ; index++ ) {
      if ( hooks.cancelled() ) throw new Error( "cancelled" );
      const first = starts[ index ];
      const after = index + 1 < starts.length ? starts[ index + 1 ] : pageCount;
      const name = LocalSplitPages.fileName( LocalPages.stem( sourceName ) , first , after - 1 , pageCount );
      const target = work + "/" + ( hooks.prefix || "" ) + String( index + 1 ).padStart( 5 , "0" ) + ".pdf";
      await LocalCut.cut( qpdf , source , Array.from( { length: after - first } , ( _ , at ) => first + at ) , target );
      await hooks.output( name , target , { pages: after - first , first_page: first + 1 , last_page: after , title: "" } );
      hooks.progress( 0.5 + 0.5 * after / pageCount , name );
    }
    return { files: starts.length , found: found.length };
  },
};

if ( typeof module !== "undefined" && module.exports ) module.exports = { LocalSplitText };
