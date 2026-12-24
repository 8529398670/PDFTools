// Add bookmarks from a typed list, in the browser: app/actions/add_bookmarks.py.
const LocalAddBookmarks = {
  DEFAULTS: { outline: "" },
  DEPTH_LIMIT: 32,

  // [ tree as LocalSplit.finish takes it , how many ].
  parse( text , pageCount ) {
    const top = [];
    const above = [];
    let count = 0;
    for ( const line of text.split( /\r\n|\r|\n/ ) ) {
      if ( !line.trim() ) continue;
      const match = /^([ \t]*)([0-9]{1,7})[ \t]+(\S.*)$/.exec( line );
      if ( !match ) throw new Error( "bad_bookmarks" );
      const page = Number( match[ 2 ] );
      if ( page < 1 || page > pageCount ) throw new Error( "bad_pages" );
      const indent = match[ 1 ].replaceAll( "\t" , "    " ).length;
      while ( above.length && above[ above.length - 1 ].indent >= indent ) above.pop();
      if ( above.length >= this.DEPTH_LIMIT ) throw new Error( "bad_bookmarks" );
      const item = { title: match[ 3 ].trim() , page: page - 1 , children: [] };
      ( above.length ? above[ above.length - 1 ].item.children : top ).push( item );
      above.push( { indent , item } );
      count += 1;
    }
    if ( !count ) throw new Error( "bookmarks_needed" );
    return [ top , count ];
  },

  async run( qpdf , source , work , options , hooks , sourceName ) {
    options = Object.assign( {} , this.DEFAULTS , options );
    hooks.progress( 0 , "" );
    const pageCount = LocalSplit.pageCount( qpdf , source );
    const [ tree , count ] = this.parse( options.outline , pageCount );
    const target = work + "/" + ( hooks.prefix || "" ) + "bookmarked.pdf";
    await qpdf.prepare( target );
    LocalSplit.finish( qpdf , { mark: null , tree } , source , target );
    return { pages: await LocalDrawing.handOver( target , hooks , pageCount , sourceName , "bookmarked" ) , bookmarks: count };
  },
};

if ( typeof module !== "undefined" && module.exports ) module.exports = { LocalAddBookmarks };
