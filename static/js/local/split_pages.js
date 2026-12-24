// Split by pages, in the browser: app/actions/split_pages.py.
const LocalSplitPages = {
  DEFAULTS: { mode: "every" , every: 1 , pages: "" },

  // The first and last page of each file, from 0.
  plan( options , pageCount ) {
    let starts;
    if ( options.mode === "at" ) {
      starts = Array.from( new Set( [ 0 , ...LocalPages.parseChosen( options.pages , pageCount ) ] ) ).sort( ( a , b ) => a - b );
    } else {
      starts = [];
      for ( let first = 0 ; first < pageCount ; first += options.every ) starts.push( first );
    }
    return starts.map( ( first , index ) => [ first , ( index + 1 < starts.length ? starts[ index + 1 ] : pageCount ) - 1 ] );
  },

  fileName( stem , first , last , pageCount ) {
    const padded = ( page ) => String( page + 1 ).padStart( String( pageCount ).length , "0" );
    return stem + ( first === last ? " - page " + padded( first ) : " - pages " + padded( first ) + "-" + padded( last ) ) + ".pdf";
  },

  async run( qpdf , source , work , options , hooks , sourceName ) {
    options = Object.assign( {} , this.DEFAULTS , options );
    hooks.progress( 0 , "" );
    const pageCount = LocalSplit.pageCount( qpdf , source );
    const parts = this.plan( options , pageCount );
    for ( let index = 0 ; index < parts.length ; index++ ) {
      if ( hooks.cancelled() ) throw new Error( "cancelled" );
      const [ first , last ] = parts[ index ];
      const name = this.fileName( LocalPages.stem( sourceName ) , first , last , pageCount );
      const target = work + "/" + ( hooks.prefix || "" ) + String( index + 1 ).padStart( 5 , "0" ) + ".pdf";
      await LocalCut.cut( qpdf , source , Array.from( { length: last - first + 1 } , ( _ , at ) => first + at ) , target );
      await hooks.output( name , target , { pages: last - first + 1 , first_page: first + 1 , last_page: last + 1 , title: "" } );
      hooks.progress( ( last + 1 ) / pageCount , name );
    }
    return { files: parts.length };
  },
};

if ( typeof module !== "undefined" && module.exports ) module.exports = { LocalSplitPages };
